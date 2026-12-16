from fastapi.testclient import TestClient

from app import ADD_MODEL, ADD_PLAN, CANCEL, FILTER, app


def send(client, update_id, text, *, sender=42, secret="test-secret"):
    return client.post(
        "/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": secret},
        json={"update_id": update_id, "message": {
            "from": {"id": sender}, "chat": {"id": sender, "type": "private"}, "text": text,
        }},
    )


def test_webhook_rejects_bad_secret_and_ignores_unknown_user(monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "42")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as client:
        assert send(client, 1, "/add_model NVIDIA | RTX 4090 | 24", secret="incorrect").status_code == 403
        assert send(client, 2, "/plans", sender=99).json() == {"ok": True}
        menu = send(client, 3, "/start").json()
        assert {"text": ADD_MODEL} in menu["reply_markup"]["keyboard"][0]


def test_telegram_registers_and_queries_catalog_once_per_update(conn, database_url, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "42")
    monkeypatch.setenv("DATABASE_URL", database_url)
    conn.execute("TRUNCATE cloudgpu_meta.telegram_receipt")

    with TestClient(app) as client:
        command = "/add_model NVIDIA | RTX 4090 | 24"
        result = send(client, 1, command).json()
        assert result["method"] == "sendMessage"
        assert send(client, 1, command).json() == result
        assert conn.execute("SELECT count(*) AS total FROM gpu_model").fetchone()["total"] == 1
        model_id = conn.execute("SELECT model_id FROM gpu_model").fetchone()["model_id"]

        assert "وجود ندارد" in send(client, 2, "/add_plan 999 | Invalid | 4 | 16 | 80 | 100").json()["text"]
        assert "ثبت شد" in send(client, 3, f"/add_plan {model_id} | Pro | 8 | 32 | 100 | 250").json()["text"]
        assert "ثبت شد" in send(client, 4, f"/add_plan {model_id} | Starter | 4 | 16 | 80 | 100").json()["text"]
        reply = send(client, 5, f"/plans_by_model {model_id}").json()["text"]
        assert reply.count("RTX 4090") == 2
        assert reply.index("Starter") < reply.index("Pro")
        assert send(client, 6, "/plans").json()["text"] == reply
        assert "پیدا نشد" in send(client, 7, "/plans_by_model 999").json()["text"]


def test_telegram_guided_inputs_and_keyboard(conn, database_url, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "42")
    monkeypatch.setenv("DATABASE_URL", database_url)
    conn.execute("TRUNCATE cloudgpu_meta.telegram_receipt, cloudgpu_meta.telegram_draft")

    with TestClient(app) as client:
        assert "1/3" in send(client, 1, ADD_MODEL).json()["text"]
        step = send(client, 2, "NVIDIA").json()
        assert "2/3" in step["text"]
        assert send(client, 2, "NVIDIA").json() == step
        assert "3/3" in send(client, 3, "RTX 4090").json()["text"]
        assert "⚠️" in send(client, 4, "0").json()["text"]
        assert "✅" in send(client, 5, "۲۴").json()["text"]
        assert send(client, 5, "۲۴").json()["text"].startswith("✅")
        assert conn.execute("SELECT COUNT(*) AS n FROM gpu_model").fetchone()["n"] == 1

        model_button = send(client, 6, ADD_PLAN).json()["reply_markup"]["keyboard"][0][0]["text"]
        assert "RTX 4090" in model_button
        for update_id, answer in enumerate((model_button, "Starter", "4", "۱۶٫۵", "80"), 7):
            assert f"{update_id - 5}/6" in send(client, update_id, answer).json()["text"]
        assert "✅" in send(client, 12, "120000").json()["text"]
        assert conn.execute("SELECT ram_gb FROM plan").fetchone()["ram_gb"] == 16.5

        assert "1/1" in send(client, 13, FILTER).json()["text"]
        filtered = send(client, 14, model_button).json()["text"]
        assert "Starter" in filtered and "120,000" in filtered
        assert "1/3" in send(client, 15, ADD_MODEL).json()["text"]
        assert "لغو شد" in send(client, 16, CANCEL).json()["text"]
        assert send(client, 17, "AMD").json()["reply_markup"]["keyboard"][0][0]["text"] == ADD_MODEL
