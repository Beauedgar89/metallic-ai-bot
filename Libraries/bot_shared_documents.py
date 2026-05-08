import io


def _extract_text_from_pdf(file_bytes: bytes, logger) -> str:
    try:
        import pypdf

        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
        pages = []
        for page in reader.pages:
            text = page.extract_text()
            if text:
                pages.append(text.strip())
        return "\n\n".join(pages)
    except Exception as exc:
        logger.error("PDF extraction failed: %s", exc)
        return ""


def _extract_text_from_docx(file_bytes: bytes, logger) -> str:
    try:
        import docx

        document = docx.Document(io.BytesIO(file_bytes))
        paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        return "\n\n".join(paragraphs)
    except Exception as exc:
        logger.error("DOCX extraction failed: %s", exc)
        return ""


def _extract_text_from_xlsx(file_bytes: bytes, logger, pd_module) -> str:
    try:
        dataframes = pd_module.read_excel(io.BytesIO(file_bytes), sheet_name=None)
        chunks = []
        for sheet_name, dataframe in dataframes.items():
            chunks.append(f"Sheet: {sheet_name}")
            chunks.append(dataframe.to_string(index=False))
        return "\n\n".join(chunks)
    except Exception as exc:
        logger.error("XLSX extraction failed: %s", exc)
        return ""


def _extract_text_from_csv(file_bytes: bytes, logger, pd_module) -> str:
    try:
        dataframe = pd_module.read_csv(io.BytesIO(file_bytes))
        return dataframe.to_string(index=False)
    except Exception as exc:
        logger.error("CSV extraction failed: %s", exc)
        return ""


def extract_text(filename: str, file_bytes: bytes, logger, pd_module) -> str:
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        return _extract_text_from_pdf(file_bytes, logger)
    if ext == "docx":
        return _extract_text_from_docx(file_bytes, logger)
    if ext in ("xlsx", "xls"):
        return _extract_text_from_xlsx(file_bytes, logger, pd_module)
    if ext == "csv":
        return _extract_text_from_csv(file_bytes, logger, pd_module)
    if ext in ("txt", "md"):
        try:
            return file_bytes.decode("utf-8")
        except Exception:
            return file_bytes.decode("latin-1", errors="replace")
    logger.warning("Unsupported file type: %s", ext)
    return ""
