from __future__ import annotations

import logging
from app.config.settings import settings


def _resolve_level(default: int = logging.INFO) -> int:
    level = getattr(logging, settings.log_level.upper(), None)
    return level if isinstance(level, int) else default


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(_resolve_level())
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
        logger.addHandler(handler)

    return logger


logger = get_logger("baseline_voip_esl")
