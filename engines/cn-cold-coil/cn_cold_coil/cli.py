"""Entrada JSON para o executor e para a integração com o aplicativo."""

import argparse
import json
from pathlib import Path

from .motor import simulate_grid


def main():
    parser = argparse.ArgumentParser(prog="cn-cold-coil")
    parser.add_argument("config", type=Path, help="Configuração da máquina em JSON")
    parser.add_argument("conditions", type=Path, help="Lista de condições em JSON")
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--segments", type=int, default=12)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    conditions = json.loads(args.conditions.read_text(encoding="utf-8-sig"))
    result = simulate_grid(config, conditions, segments=args.segments)
    response = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output is None:
        print(response, end="")
    else:
        args.output.write_text(response, encoding="utf-8")


if __name__ == "__main__":
    main()
