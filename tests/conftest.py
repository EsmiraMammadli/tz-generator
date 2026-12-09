import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="tz_test_")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["FILES_DIR"] = f"{_tmp}/files"
os.environ["MOCK_LLM"] = "1"
os.environ["RATE_LIMIT_PER_MIN"] = "1000"
os.environ.setdefault("SHOW_ESTIMATES", "1")  # köhnə testlər hesablamanı yoxlayır; defolt davranış ayrıca test olunur


def _pdf_available() -> bool:
    """WeasyPrint Windows-da GTK kitabxanası olmadan işləmir: PDF testləri orada atlanır (DOCX təsir olunmur)."""
    try:
        import weasyprint  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


PDF_OK = _pdf_available()


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Hər test təmiz limitlə başlayır: test dəsti dəqiqədə minlərlə sorğu göndərir və paylaşılan IP limitini aşardı."""
    from app import main
    for name in ("limiter", "msg_limiter", "upload_limiter"):
        lim = getattr(main, name, None)
        if lim is not None:
            lim._hits.clear()
    yield
