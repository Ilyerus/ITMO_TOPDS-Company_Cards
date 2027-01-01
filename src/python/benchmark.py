"""Сравнение перебора, группировки и добавления новой порции карточек."""
import argparse
import csv
import os
import platform
import statistics
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryFile, TemporaryDirectory
from urllib.parse import urlsplit

from src.python.link import read_cards, read_labels, POINT, NETWORK
from src.python.dataset import BUILD, paths
from src.python.normalize import normalize_card, FIELDS, CATALOGS


def hardware():
    """Only public hardware characteristics, captured on the benchmark host."""
    if platform.system() == "Darwin":
        def sysctl(key):
            return subprocess.check_output(["sysctl", "-n", key], text=True).strip()
        return (sysctl("machdep.cpu.brand_string"), sysctl("hw.physicalcpu"),
                round(int(sysctl("hw.memsize")) / 2**30, 1), f"macOS {platform.mac_ver()[0]}")
    cpu = platform.machine()
    info = Path("/proc/cpuinfo")
    if info.exists():
        cpu = next((line.split(":", 1)[1].strip() for line in info.read_text().splitlines()
                    if line.startswith("model name") and ":" in line), cpu)
    memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return cpu, "", round(memory / 2**30, 1), platform.system()


def save(folder, name, header, rows):
    with (folder / name).open("x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header.split())
        writer.writerows(rows)


def run(binary, mode, lines, old, repeats):
    payload = (str(len(lines)) + "\n" + "\n".join(lines) + "\n").encode()
    timings, peaks = [], []
    with TemporaryFile() as out:
        for _ in range(repeats):
            out.seek(0)
            out.truncate()
            subprocess.run([binary, mode, str(old)], input=payload, stdout=out, check=True)
            out.seek(0)
            comparisons, elapsed, peak = out.readline().split()
            timings.append(float(elapsed))
            peaks.append(int(peak))
        groups = []
        pairs = {}
        for line in out:
            left, right, value = line.decode().rstrip("\n").split("\t", 2)
            if left == "group":
                kind, key = value.split(":", 1)
                groups.append((kind, key.replace("\t", " / "), int(right)))
            else:
                pairs[int(left), int(right)] = value
    return (int(comparisons), statistics.median(timings), max(peaks)), pairs, groups


def graph_experiment(binary, keys, edges, basis):
    def components(links):
        payload = f"{len(keys)}\n" + "".join(f"{a} {b}\n" for a, b in sorted(links))
        result = subprocess.check_output([binary, "graph"], input=payload, text=True)
        return list(map(int, result.split()))

    base = components(edges)
    sizes = Counter(base)
    roots = [root for root, size in sizes.most_common()]
    cases = [("baseline", None, base)]
    if len(roots) > 1:
        bridge = tuple(roots[:2])
        cases.append(("add_cross_link", bridge, components(edges | {bridge})))
    if edges:
        degree = Counter(v for edge in edges for v in edge)
        removed = min(edges, key=lambda p: (min(degree[p[0]], degree[p[1]]), p))
        cases.append(("drop_link", removed, components(edges - {removed})))
    for scenario, edge, roots in cases:
        counts = Counter(roots)
        connected = sum(n * (n - 1) // 2 for n in counts.values())
        yield (basis, scenario, keys[edge[0]] if edge else "", keys[edge[1]] if edge else "",
               len(counts), max(counts.values()), connected)


def catalog(url):
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return next((d for d in CATALOGS if host == d or host.endswith("." + d)), "")


def benchmark(files, binary, output, sizes=None, split=None, repeats=3, full_limit=500, review=None):
    cards = read_cards(files)
    keys = list(cards)
    n = len(keys)
    sizes = sorted(set(sizes or [min(n, s) for s in (25, 50, 92, 500, 1000, 2000)]) | {n})
    if min(sizes) < 2 or max(sizes) > n or repeats < 1 or full_limit < 2:
        raise ValueError("Проверьте объёмы данных, число повторов и предел перебора")
    if split is not None and not 0 < split < n:
        raise ValueError("Нужны непустые старая и новая порции")
    labels = read_labels(review, {k: i for i, k in enumerate(keys)})
    lines, hosts = [], []
    for row in cards.values():
        normal = normalize_card(row)
        lines.append("\t".join(normal[f] for f in FIELDS))
        hosts.append(catalog(row["url"]))
    output.mkdir(parents=True, exist_ok=False)
    metrics, groups, checks, lost = [], [], [], []
    kinds = {"a": "address", "n": "name", "w": "word", "d": "domain"}
    for size in sizes:
        old = split if size == n and split is not None else size * 4 // 5
        total = size * (size - 1) // 2
        stats, indexed, buckets = run(binary, "index", lines[:size], 0, repeats)
        if len(indexed) != stats[0]:
            raise RuntimeError("Повторное сравнение пары")
        metrics.append((size, "index", 0, total, *stats, repeats))
        delta, updated, _ = run(binary, "append", lines[:size], old, repeats)
        if updated != indexed or delta[0] != sum(b >= old for a, b in indexed):
            raise RuntimeError("Результат добавления отличается от пересчёта")
        del updated
        metrics.append((size, "append", old, total - old * (old - 1) // 2, *delta, repeats))
        for kind, key, count in buckets:
            groups.append((size, kinds[kind], key, count, count * (count - 1) // 2, ""))
        # Дополнительные пары, если ошибочно группировать по домену каталога.
        same_host = Counter(hosts[a] for a, b in indexed if hosts[a] == hosts[b])
        for host, count in Counter(hosts[:size]).items():
            if host:
                cost = count * (count - 1) // 2
                groups.append((size, "catalog_control", host, count, cost, cost - same_host[host]))
        missed = points = ""
        if size <= full_limit:
            brute, positives, _ = run(binary, "full", lines[:size], 0, repeats)
            if brute[0] != total or any(positives.get(p) != v for p, v in indexed.items() if v in ("P", "N")):
                raise RuntimeError("Несогласованные результаты перебора")
            metrics.append((size, "full", 0, total, *brute, repeats))
            points = sum(v == "P" for v in positives.values())
            missed = sum(p not in indexed and v == "P" for p, v in positives.items())
            for (a, b), v in positives.items():
                if (a, b) not in indexed:
                    lost.append((size, keys[a], keys[b], POINT if v == "P" else NETWORK))
        gold = {p for p, v in labels.items() if v == POINT and p[1] < size}
        checks.append((size, old, len(indexed), round(100 * (1 - len(indexed) / total), 4),
                       True, points, missed, len(gold), len(gold.intersection(indexed))))
    save(output, "performance.csv", "cards mode old_cards possible_pairs comparisons median_ms peak_kib repeats", metrics)
    save(output, "hardware.csv", "cpu cores ram_gib system", [hardware()])
    save(output, "comparison.csv", "cards old_cards candidates saved_pct append_equal full_points missed_points verified_points retained_points", checks)
    groups.sort(key=lambda r: (r[0], -r[3], r[1], r[2]))
    save(output, "groups.csv", "cards kind key members raw_pairs extra_pairs", groups)
    save(output, "missed.csv", "cards left right prediction", lost)
    edges = {p for p, v in labels.items() if v == POINT}
    basis = "review" if edges else "prediction"
    if basis == "prediction":
        edges = {p for p, v in indexed.items() if v == "P"}
    save(output, "graph.csv", "basis scenario left right components largest connected_pairs",
         graph_experiment(binary, keys, edges, basis))
    print(f"{n} карточек, {len(indexed)} кандидатов, результаты в {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    base, extra = paths()
    parser.add_argument("files", nargs="*", type=Path, default=base + extra)
    parser.add_argument("--binary", type=Path, default=BUILD / "link_benchmark")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sizes", type=int, nargs="+")
    parser.add_argument("--split", type=int)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--full-limit", type=int, default=500)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--replace", action="store_true")
    args = vars(parser.parse_args())
    if args.pop("replace"):
        output = args.pop("output")
        output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output) as temp:
            target = Path(temp) / "reports"
            benchmark(output=target, **args)
            for path in target.iterdir():
                path.replace(output / path.name)
    else:
        benchmark(**args)
