import importlib
import time

from fastapi.testclient import TestClient


def test_upload_rate_and_edit_layout(sample_vod, settings):
    import clipforge.web as web
    web = importlib.reload(web)  # pick up the test data dir
    client = TestClient(web.app)
    assert "ClipForge" in client.get("/").text

    with sample_vod.open("rb") as fh:
        r = client.post("/api/jobs", files={"file": ("vod.mp4", fh, "video/mp4")},
                        data={"n_clips": "2", "clip_len": "10"})
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]
    for _ in range(120):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.5)
    assert job["status"] == "done", job
    assert len(job["clips"]) == 2

    clip = job["clips"][0]
    assert client.get(clip["video"]).headers["content-type"] == "video/mp4"
    assert client.get(f"/api/jobs/{job_id}/frame?t=5").headers["content-type"] == "image/jpeg"

    r = client.post(f"/api/clips/{clip['id']}/rate", json={"vote": "up"})
    assert r.json()["ratings"] == 1

    layout = {"mode": "split", "split": 0.4,
              "webcam": {"x": 0.0, "y": 0.0, "w": 0.3, "h": 0.25},
              "content": {"x": 0.3, "y": 0.0, "w": 0.4, "h": 1.0}}
    r = client.post(f"/api/clips/{clip['id']}/layout", json=layout)
    assert r.status_code == 200, r.text
    assert r.json()["layout"]["split"] == 0.4


def test_rejects_bad_settings(settings):
    import clipforge.web as web
    web = importlib.reload(web)
    client = TestClient(web.app)
    r = client.post("/api/jobs", files={"file": ("x.mp4", b"x", "video/mp4")}, data={"n_clips": "50", "clip_len": "30"})
    assert r.status_code == 400
