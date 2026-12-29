# InBlog

A Django blogging platform.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Admin: `/manage/`. API docs: `/api/docs/`.

Set a private, stable `EMAIL_DATA_KEY` in `.env` for encrypted email storage and password resets. Never commit or rotate this key without re-encrypting stored addresses.
