"""Run with FRAMEWATCH_BROWSER=chromium (or firefox, webkit, chrome) after tools/site.py."""

import csv
import json
import os
import re
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

from framewatch import DEMO
from framewatch.detection import Settings
from framewatch.media import inspect_video
from framewatch.report import json_report
from framewatch.review import save_review, summarize

ENGINE = os.environ.get("FRAMEWATCH_BROWSER")
WINDOWS_WEBKIT = ENGINE == "webkit" and sys.platform == "win32"
if not ENGINE:
    pytest.skip("Set FRAMEWATCH_BROWSER to test the review UI", allow_module_level=True)

from playwright.sync_api import expect, sync_playwright  # noqa: E402

ROOT = Path(__file__).parents[1]
SITE = ROOT / "build/pages"
URL = os.environ.get("FRAMEWATCH_URL", (SITE / "index.html").as_uri())


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        if ENGINE == "chrome":
            instance = pw.chromium.launch(channel="chrome")
        else:
            instance = getattr(pw, ENGINE).launch()
        yield instance
        instance.close()


@pytest.fixture
def page(browser):
    errors = []
    view = browser.new_page(locale="ru-RU", viewport={"width": 1440, "height": 960})
    view.set_default_timeout(15_000)
    view.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        yield view
    finally:
        view.context.close()
    assert not errors


@pytest.fixture(scope="module")
def clip():
    return inspect_video(DEMO)


def open_demo(page, url=URL):
    page.goto(url, wait_until="domcontentloaded", timeout=45_000)
    expect(page.locator("#compare")).to_be_visible(timeout=20_000)
    expect(page.locator(".item")).to_have_count(4)


def download(page, selector, target):
    with page.expect_download() as action:
        page.locator(selector).click()
    action.value.save_as(target)
    assert action.value.suggested_filename.endswith(target.suffix)


def test_demo_uses_detector_without_loading_full_video(page, clip):
    requests = []
    page.on("request", lambda req: requests.append(req.url))
    open_demo(page)
    data = json.loads(page.locator("#data").text_content())
    assert data["analysis"] == json.loads(json_report(clip))
    assert not any(url.endswith((".mp4", ".webm")) for url in requests)
    assert page.locator("#before").evaluate("c => [c.width, c.height]") == [1280, 720]
    expect(page.locator("#left-time")).to_have_text("00:03.50")
    expect(page.locator("#right-time")).to_have_text("00:05.38")
    expect(page.locator("#evidence")).to_contain_text("5,9")
    slider = page.locator("#split")
    slider.press("Home")
    expect(slider).to_have_value("0")
    slider.press("ArrowRight")
    expect(slider).to_have_value("1")
    box = slider.bounding_box()
    slider.click(position={"x": 0.77 * box["width"], "y": 30})
    assert 73 <= int(slider.input_value()) <= 81
    expect(page.locator("#compare")).to_have_css("--cut", slider.input_value() + "%")


def test_deep_link_selection_and_cancelled_loads(page):
    open_demo(page, URL + "#event-2")
    expect(page.locator("#kind")).to_have_text("Зависание")
    expect(page.locator("[data-metric='2']")).to_have_attribute("aria-pressed", "true")
    page.evaluate("""() => {
        const rows = document.querySelectorAll('.item');
        for (const i of [1, 0, 3, 0, 2]) rows[i].click();
    }""")
    expect(page.locator("#compare")).to_be_visible()
    expect(page.locator("#kind")).to_have_text("Тёмный кадр")
    expect(page.locator("#value")).to_have_text("3,3/255")
    expect(page.locator(".item[aria-current]")).to_have_count(1)
    page.keyboard.press("k")
    expect(page.locator("#compare")).to_be_visible()
    expect(page.locator("#kind")).to_have_text("Пересвет")
    expect(page.locator("#value")).to_have_text("246,9/255")
    page.locator("[data-metric='2']").click()
    expect(page.locator("#value")).to_have_text(re.compile(r"%$"))
    page.keyboard.press("j")
    expect(page.locator("#kind")).to_have_text("Тёмный кадр")
    if URL.startswith("https:"):
        expect(page).to_have_url(URL + "#event-3")


def test_playback_and_replay_with_context(page):
    open_demo(page)
    video = page.locator("#video")
    page.locator("#play").click()
    expect(video).to_be_visible()
    expect(video).to_have_js_property("muted", True)
    expect(video).to_have_js_property("paused", False)
    expect(page.locator("#elapsed")).to_have_text(re.compile(r"00:0[4-8]\.\d+"), timeout=20000)
    page.locator("#play").click()
    expect(video).to_have_js_property("paused", True)
    page.locator(".item").nth(1).click()
    page.locator("#speed").select_option("2")
    page.locator("#loop").click()
    expect(video).to_have_js_property("playbackRate", 2)
    expect(page.locator("#loop")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#elapsed")).to_have_text(re.compile(r"00:1[12]\.\d+"))
    # At 2x the context is visible for 325 ms. Observe the actual seek back
    # to the loop start instead of sampling the clock during that short window.
    rewind = video.evaluate("""v => new Promise(resolve => {
        const timer = setTimeout(() => resolve(-1), 9000);
        v.addEventListener('seeking', () => {
            clearTimeout(timer);
            resolve(v.currentTime);
        }, {once: true});
    })""")
    assert rewind == pytest.approx(9.35, abs=0.1)
    page.locator("#loop").click()
    expect(video).to_have_js_property("paused", True)
    expect(page.locator("#loop")).to_have_attribute("aria-pressed", "false")
    page.locator("#toggle").click()
    expect(page.locator("#compare")).to_be_visible()


def test_scrub_and_loop_switches_to_selected_event(page):
    open_demo(page)
    slider = page.locator("#scrub")
    width = slider.bounding_box()["width"]
    slider.click(position={"x": width * 0.58, "y": 8})
    expect(page.locator("#video")).to_be_visible()
    expect(page.locator(".item[aria-current]")).to_contain_text("Тёмный кадр")
    expect(page.locator("#elapsed")).to_have_text(re.compile(r"00:18\.\d+"))
    slider.press("Home")
    expect(page.locator("#elapsed")).to_have_text("00:00.00")
    slider.press("ArrowRight")
    expect(page.locator("#elapsed")).to_have_text("00:00.13")
    page.locator("#toggle").click()
    expect(page.locator("#compare")).to_be_visible()
    expect(page.locator("#kind")).to_have_text("Тёмный кадр")


def test_decisions_round_trip_across_browser_and_python(page, clip, tmp_path):
    open_demo(page)
    page.locator("#confirmed").click()
    page.locator(".item").nth(1).click()
    page.keyboard.press("2")
    page.locator(".item").nth(3).click()
    page.keyboard.press("1")
    expect(page.locator("#progress")).to_contain_text("3 / 4")
    page.locator("#report").click()
    marks, table = tmp_path / "отметки.json", tmp_path / "проверка.csv"
    download(page, "#json", marks)
    download(page, "#csv", table)
    result = summarize(marks, clip)
    assert result["confirmed"] == {"count": 2, "duration_s": 5.25}
    assert result["dismissed"]["duration_s"] == 3
    with table.open(encoding="utf-8-sig", newline="") as stream:
        assert [r["verdict"] for r in csv.DictReader(stream)] == [
            "confirmed",
            "dismissed",
            "pending",
            "confirmed",
        ]
    page.keyboard.press("Escape")
    page.locator("#confirmed").click()
    expect(page.locator("#progress")).to_contain_text("2 / 4")
    page.locator("#report").click()
    malformed = json.loads(marks.read_bytes())
    malformed["events"][3]["end_s"] = 23
    upload = page.locator("#marks-file")
    upload.set_input_files(
        {
            "name": "wrong.json",
            "mimeType": "application/json",
            "buffer": json.dumps(malformed).encode(),
        }
    )
    expect(page.locator("#bad-file")).to_contain_text("№4")
    expect(page.locator("#progress")).to_contain_text("2 / 4")
    upload.set_input_files(marks)
    expect(page.locator("#exports")).to_be_hidden()
    expect(page.locator("#progress")).to_contain_text("3 / 4")
    expect(page.locator("#confirmed")).to_have_attribute("aria-pressed", "true")
    page.evaluate('window.dispatchEvent(new Event("beforeprint"))')
    expect(page.locator("#paper tbody tr")).to_have_count(4)
    expect(page.locator("#paper tbody tr").nth(1)).to_contain_text("В норме")
    expect(page.locator("#paper img, #paper canvas, #paper video")).to_have_count(0)


def test_unreadable_video_preserves_decisions_and_offline_export(page, clip, tmp_path):
    page.context.set_offline(True)
    requests = []
    page.on("request", lambda req: requests.append(req.url))
    path = tmp_path / "проверка записи.html"
    save_review(path, clip)
    page.goto(path.as_uri())
    expect(page.locator("#placeholder")).to_be_visible()
    expect(page.locator("#play")).to_be_disabled()
    page.locator("#confirmed").click()
    upload = page.locator("#video-file")
    upload.set_input_files({"name": "bad.mp4", "mimeType": "video/mp4", "buffer": b"not video"})
    expect(page.locator("#notice")).to_contain_text("Браузер не смог")
    expect(page.locator("#notice")).to_contain_text("Отчёт")
    expect(page.locator("#placeholder")).to_be_visible()
    expect(page.locator("#attach")).to_be_enabled()
    if WINDOWS_WEBKIT:
        # This Playwright port can open file:// MP4, but rejects blob: media.
        upload.set_input_files(DEMO)
        expect(page.locator("#notice")).to_be_visible()
        expect(page.locator("#notice")).to_contain_text("настольный FrameWatch")
        expect(page.locator("#placeholder")).to_be_visible()
    page.locator(".item").nth(2).click()
    page.locator("#dismissed").click()
    page.locator("#report").click()
    marks = tmp_path / "marks.json"
    download(page, "#json", marks)
    summary = summarize(marks, clip)
    assert summary["confirmed"] == {"count": 1, "duration_s": 2.75}
    assert summary["dismissed"] == {"count": 1, "duration_s": 2.25}
    assert not [url for url in requests if url.startswith(("http:", "https:"))]


@pytest.mark.skipif(WINDOWS_WEBKIT, reason="Windows WebKit does not support blob: video playback")
def test_standalone_analysis_stays_offline_and_discards_video(page, clip, tmp_path):
    page.context.set_offline(True)
    requests = []
    page.on("request", lambda req: requests.append(req.url))
    path = tmp_path / "проверка записи.html"
    save_review(path, clip)
    page.goto(path.as_uri())
    page.locator("#confirmed").click()
    upload = page.locator("#video-file")
    # Use the alternate WebM to exercise browser decoding even without H.264.
    can_play = page.locator("video").evaluate(
        "v => !!v.canPlayType('video/mp4; codecs=\"avc1.64001f\"')"
    )
    if can_play:
        upload.set_input_files(DEMO)
    else:
        alt = SITE / "preview.webm"
        page.goto("about:blank")
        path = tmp_path / "webm.html"
        save_review(path, inspect_video(alt))
        page.goto(path.as_uri())
        page.locator("#confirmed").click()
        upload.set_input_files(alt)
    expect(page.locator("#compare")).to_be_visible(timeout=15000)
    page.locator(".item").filter(has_text="Тёмный кадр").click()
    expect(page.locator("#compare")).to_be_visible()
    assert (
        page.locator("#during").evaluate("c => c.getContext('2d').getImageData(10,10,1,1).data[0]")
        < 20
    )
    page.locator("#detach").click()
    expect(page.locator("#placeholder")).to_be_visible()
    assert not page.locator("#video").get_attribute("src")
    assert page.locator("#during").evaluate("c=>c.width") == 1
    expect(page.locator("#progress")).to_contain_text("1 /")
    assert not [url for url in requests if url.startswith(("http:", "https:"))]


@pytest.mark.skipif(WINDOWS_WEBKIT, reason="Windows WebKit lacks a usable VP9 decoder")
def test_webm_playback_when_mp4_is_unavailable(page, tmp_path):
    # Keep the real image assets and VP9 stream but make the preferred MP4 unreadable.
    with ZipFile(ROOT / "dist/FrameWatch-0.2.0-demo.zip") as bundle:
        for name in bundle.namelist():
            if not name.endswith(".mp4"):
                bundle.extract(name, tmp_path)
    root = tmp_path / "FrameWatch"
    (root / "video.mp4").write_bytes(b"invalid mp4")
    page.context.set_offline(True)
    open_demo(page, (root / "index.html").as_uri() + "#event-2")
    video = page.locator("#video")
    page.locator("#loop").click()
    expect(video).to_have_attribute("src", "preview.webm", timeout=15000)
    expect(video).to_have_js_property("videoWidth", 960, timeout=15000)
    expect(video).to_have_js_property("paused", False)
    expect(page.locator("#elapsed")).to_have_text(re.compile(r"00:1[012]\.\d+"), timeout=15000)
    expect(page.locator("#loop")).to_have_attribute("aria-pressed", "true")
    page.locator("#loop").click()
    page.locator("#toggle").click()
    expect(page.locator("#kind")).to_have_text("Зависание")
    expect(page.locator("#compare")).to_be_visible()


def test_empty_report_and_incompatible_video(page, clip, tmp_path):
    path = tmp_path / "empty.html"
    save_review(path, clip, Settings(min_duration=10))
    page.goto(path.as_uri())
    expect(page.locator("#empty")).to_be_visible()
    expect(page.locator("#inspector")).to_be_hidden()
    page.locator("#video-file").set_input_files(SITE / "preview.webm")
    expect(page.locator("#notice")).to_contain_text(re.compile("Размеры|Браузер"))
    expect(page.locator("#placeholder")).to_be_visible()
    expect(page.locator("#toggle")).to_be_disabled()
    page.locator("#report").click()
    decisions = tmp_path / "empty.json"
    download(page, "#json", decisions)
    assert summarize(decisions, clip, Settings(min_duration=10))["events"] == 0


def test_responsive_layout_and_native_dialogs(page):
    open_demo(page)
    for width in (320, 375, 390, 735, 980, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 872})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("#events").evaluate("e => e.scrollHeight - e.clientHeight <= 1")
    page.set_viewport_size({"width": 320, "height": 640})
    for trigger, dialog in [("help", "about"), ("report", "exports")]:
        page.locator(f"#{trigger}").click()
        overlay = page.locator(f"#{dialog}")
        expect(overlay).to_be_visible()
        assert overlay.evaluate("d => d.scrollWidth <= d.clientWidth")
        page.keyboard.press("Escape")
        expect(overlay).to_be_hidden()


def test_archive_works_without_http_or_an_installed_application(page, tmp_path):
    archive = ROOT / "dist/FrameWatch-0.2.0-demo.zip"
    with ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert {f"FrameWatch/{p.name}" for p in SITE.iterdir()} == set(bundle.namelist())
        bundle.extractall(tmp_path)
    page.context.set_offline(True)
    open_demo(page, (tmp_path / "FrameWatch/index.html").as_uri())
    page.locator(".item").nth(2).click()
    expect(page.locator("#compare")).to_be_visible()
    expect(page.locator("#kind")).to_have_text("Тёмный кадр")
    page.locator("#play").click()
    expect(page.locator("#elapsed")).to_have_text(re.compile(r"00:17\.\d+"))
