#!/usr/bin/env python3
"""Validate a pacman repository candidate catalog."""
from pathlib import Path
import csv, re, sys

def main(path: str) -> int:
    rows = list(csv.reader(Path(path).open(encoding='utf-8'), delimiter='\t'))
    if not rows:
        raise SystemExit('empty catalog')
    header, rows = rows[0], rows[1:]
    required = {'目标 Git 仓库', 'pacman 源节', '包名', '冻结版本', '基线架构', 'x86_64 处理（待验证）', '附加审核项（全部待验）'}
    missing = required - set(header)
    if missing:
        raise SystemExit(f'missing columns: {sorted(missing)}')
    idx = {name: i for i, name in enumerate(header)}
    seen = set()
    for line, row in enumerate(rows, 2):
        if len(row) != len(header):
            raise SystemExit(f'line {line}: expected {len(header)} columns, got {len(row)}')
        name = row[idx['包名']]
        source = row[idx['pacman 源节']]
        arch = row[idx['基线架构']]
        if not re.fullmatch(r'[a-z0-9][a-z0-9+._-]*', name):
            raise SystemExit(f'line {line}: invalid package name {name!r}')
        if (source, name) in seen:
            raise SystemExit(f'line {line}: duplicate {source}/{name}')
        seen.add((source, name))
        if arch not in {'aarch64', 'any'}:
            raise SystemExit(f'line {line}: unexpected baseline arch {arch!r}')
        if row[idx['x86_64 处理（待验证）']] not in {'共享 any 包', '需原生 x86_64 构建', '不适用（Y900 专用）'}:
            raise SystemExit(f'line {line}: unexpected x86_64 handling')
    print(f'OK: {len(rows)} packages, {len(seen)} unique entries')
    return 0

if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else 'catalog/packages.tsv'))
