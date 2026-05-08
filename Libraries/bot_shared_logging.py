import logging
import os


def setup_logger(name: str, log_filename: str, base_dir: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if getattr(logger, "_bot_shared_configured", False):
        return logger

    logger.setLevel(logging.DEBUG)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(funcName)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    file_handler = None
    candidate_dirs = [
        os.path.join("/tmp", "mcal_bot_logs"),
        os.path.join(os.path.expanduser("~"), "mcal_bot_logs"),
        os.path.join(base_dir, "logs"),
    ]
    for candidate_dir in candidate_dirs:
        try:
            os.makedirs(candidate_dir, exist_ok=True)
            file_handler = logging.FileHandler(
                os.path.join(candidate_dir, log_filename), encoding="utf-8"
            )
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
            logger.info("File logging active: %s", candidate_dir)
            break
        except (PermissionError, OSError):
            continue

    if file_handler is None:
        logger.warning("File logging unavailable — all writable paths failed. Console only.")

    logger._bot_shared_configured = True
    return logger
