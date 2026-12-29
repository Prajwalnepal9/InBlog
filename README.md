# InBlog

InBlog is a Django blogging site with local SQLite storage, account registration and sign-in, and post creation, reading, editing, and deletion. Stories must be at least 500 words. Signed-in readers can like and comment on stories, and post editing and deletion are limited to the post's author. New passwords use Argon2; bcrypt-SHA256 remains enabled so existing password hashes can be verified and upgraded on successful sign-in. Email addresses are encrypted at rest and looked up using a keyed HMAC.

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

Set a stable, private `EMAIL_DATA_KEY` before migrating a production database. Generate one with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` and store it in the environment; never commit it. Keep a secure backup and do not rotate it without re-encrypting stored email addresses. The migration encrypts existing user emails and clears the plaintext Django email field. Password reset depends on this key.

## Posts API

Use the versioned `/api/v1/` routes for new clients. The original `/api/` routes remain available for compatibility. OpenAPI JSON is available at `/api/schema/`, with interactive Swagger UI at `/api/docs/`.

Obtain an API token by sending `POST /api/v1/auth/token/` with a JSON body containing `username` and `password`. Send it on later requests in the `Authorization: Token <token>` header. Revoke it with `POST /api/v1/auth/logout/`. The built-in token is shared by all clients for that account and remains valid until logout or password reset; keep it private and use HTTPS outside local development. Browser clients can continue using session authentication and CSRF protection.

Anonymous requests are limited to 100 per hour, authenticated requests to 1,000 per hour, and token login attempts to 5 per minute per IP address. These limits use Django's configured cache; production deployments with multiple workers should use a shared cache.

All post and comment reads require authentication. Send a session cookie or token to `GET /api/v1/posts/`, `GET /api/v1/posts/<id>/`, and comment read routes. Authenticated users can `POST` to the collection to create posts and `PUT`, `PATCH`, or `DELETE` their own posts. Create and update requests must use `Content-Type: application/json`; fields include `title`, `excerpt`, `body`, `status`, `category`, `country` (an ISO 3166-1 alpha-2 country code), `tags`, `meta_description`, and `canonical_url`. Published stories must meet the existing 500-word minimum; drafts do not.

Post responses include `like_count`, `comment_count`, `bookmark_count`, `is_liked`, and `is_bookmarked`. Post listing supports case-insensitive search across titles, excerpts, bodies, and author usernames with `?q=term`; filter by exact username with `?author=username`. Sort with `?sort=newest`, `?sort=oldest`, or `?sort=most_liked` (default: newest). Add `page` and/or `page_size` to receive a paginated response (`count`, `next`, `previous`, `page`, `page_size`, and `results`); page size must be between 1 and 100. Without pagination parameters, the list response remains an array.

Authenticated users can read comments with `GET /api/v1/posts/<id>/comments/` and add comments there with `POST` and `{"body":"..."}`. Individual comments are readable at `/api/v1/comments/<id>/`; only their author can edit them with `PUT` or `PATCH`, or delete them with `DELETE`.

Authenticated readers can like a post with `POST /api/v1/posts/<id>/like/` and unlike it with `DELETE` on the same endpoint. These operations are idempotent and return `liked` and `like_count`. Authors cannot like their own posts.

Authenticated users can save or unsave posts with `POST` or `DELETE /api/v1/posts/<id>/bookmark/`. `GET /api/v1/bookmarks/` lists the current user's saved posts and supports the same optional pagination parameters. Bookmarking is idempotent, and users may bookmark their own posts.

The website's article pages also require a signed-in account. API errors use JSON with an `error` message; validation failures include an `errors` object with field details.

## Password reset email

Password reset email uses Gmail SMTP (`smtp.gmail.com`) over TLS on port 587. Create an ignored `.env` file in the project root with one `KEY=value` entry per line (use `=`, not `:`; do not include Markdown fences):

```dotenv
EMAIL_PORT=587
EMAIL_HOST_USER=your-address@gmail.com
EMAIL_HOST_PASSWORD=your-google-app-password
EMAIL_DATA_KEY=your-generated-fernet-key
```

Use a Google app password when required by your account, and keep credentials out of source control. For local development without SMTP credentials, add `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` to `.env` to print reset codes in the runserver console. Reset codes expire after five minutes and are limited to five attempts.
