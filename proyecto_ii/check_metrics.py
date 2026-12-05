import argparse
import json
import logging
import sys
from pathlib import Path

logger = logging.getLogger("check_metrics")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validar métricas de calidad")
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--max-error-rate", type=float, default=0.05)
    parser.add_argument("--min-rows-out", type=int, default=1)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s",
                        stream=sys.stdout)
    try:
        report = json.loads(args.metrics.read_text(encoding="utf-8"))
        if not 0 <= args.max_error_rate <= 1 or args.min_rows_out < 1:
            raise ValueError("Umbral inválido")
        if report["error_rate"] > args.max_error_rate or report["rows_out"] < args.min_rows_out:
            logger.warning("quality_gate_ko error_rate=%s rows_out=%s max_error_rate=%s min_rows_out=%s",
                           report["error_rate"], report["rows_out"], args.max_error_rate, args.min_rows_out)
            return 1
        logger.info("quality_gate_ok error_rate=%s rows_out=%s", report["error_rate"], report["rows_out"])
        return 0
    except (OSError, ValueError, KeyError):
        logger.error("quality_gate_error metrics=%s error=metrics.json inexistente o no válido", args.metrics)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
