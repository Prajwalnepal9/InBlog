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

## Posts API

The JSON API exposes `GET /api/posts/` to list posts and `GET /api/posts/<id>/` to retrieve one. Authenticated users can `POST` to the collection to create posts and `PUT`, `PATCH`, or `DELETE` their own posts. Create and update requests must use `Content-Type: application/json`; create/update fields are `title`, `excerpt`, and `body`, and the existing 500-word minimum applies. Reads are public. Writes use the site's Django session authentication and CSRF protection.

## Password reset email

Password reset email uses Gmail SMTP (`smtp.gmail.com`) over TLS on port 587. Create an ignored `.env` file in the project root with one `KEY=value` entry per line (use `=`, not `:`; do not include Markdown fences):

```dotenv
EMAIL_PORT=587
EMAIL_HOST_USER=your-address@gmail.com
EMAIL_HOST_PASSWORD=your-google-app-password
```

Use a Google app password when required by your account, and keep credentials out of source control. For local development without SMTP credentials, add `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` to `.env` to print reset codes in the runserver console. Reset codes expire after five minutes and are limited to five attempts.
