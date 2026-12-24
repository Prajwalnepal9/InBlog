# InBlog

InBlog is a Django blogging site with local SQLite storage, account registration and sign-in, and post creation, reading, editing, and deletion. Stories must be at least 500 words. Signed-in readers can like and comment on stories, and post editing and deletion are limited to the post's author. Passwords are stored using Django's BCrypt-SHA256 password hasher.

## Run locally

Python 3.10+ is recommended.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Django creates the local database at `db.sqlite3` when migrations are applied. Create an admin account with `python manage.py createsuperuser`; the admin site is at `/admin/`.

The project is configured for local development (`DEBUG=True`). Before public deployment, set a private `SECRET_KEY`, disable debug mode, configure allowed hosts and HTTPS, and use an appropriate production database and static-file server.

## Password reset email

In local development, reset codes are printed to the runserver console. For production, configure `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` (or `EMAIL_USE_SSL`), and `DEFAULT_FROM_EMAIL` in the environment so Django can send reset codes through your SMTP provider. Reset codes expire after 10 minutes and are limited to five attempts.
