import os
from functools import lru_cache

import psycopg
from azure.core.exceptions import AzureError
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobClient
from flask import Flask, Response, redirect, render_template_string, request, url_for

app = Flask(__name__)

APP_VERSION = "Version 1"

PAGE = """
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Student Registration</title>
    <style>
        * { box-sizing: border-box; }
        body { margin: 0; background: #f1f5f9; color: #172b43; font: 16px system-ui, sans-serif; }
        main { max-width: 1050px; margin: 3rem auto; padding: 0 1.25rem; }
        .layout { display: grid; grid-template-columns: 1fr 1.25fr; gap: 1.5rem; }
        section { background: white; border: 1px solid #dae3ee; border-radius: 12px; padding: 1.5rem; }
        h2 { margin-top: 0; }
        label { display: block; margin-bottom: .3rem; }
        input { width: 100%; margin-bottom: 1rem; padding: .65rem; border: 1px solid #8596aa; border-radius: 6px; font: inherit; }
        button { padding: .7rem 1.2rem; border: 0; border-radius: 6px; background: #0759ad; color: white; font: inherit; cursor: pointer; }
        img { display: block; width: 100%; aspect-ratio: 16 / 9; object-fit: contain; background: #edf2f7; }
        @media (max-width: 720px) { .layout { grid-template-columns: 1fr; } }
    </style>
</head>
<body>
<main>
    <h1>Student Registration – {{ version }}</h1>
    <div class="layout">
        <section aria-label="Registration form">
            {% if saved %}
            <p role="status">Student saved successfully.</p>
            {% endif %}
            {% if error %}
            <p role="alert">{{ error }}</p>
            {% endif %}
            <form method="post" action="{{ url_for('home') }}">
                <label for="name">Student Name</label>
                <input id="name" name="name" maxlength="100" value="{{ values.name }}" required>

                <label for="mobile">Mobile</label>
                <input id="mobile" name="mobile" type="tel" maxlength="30" value="{{ values.mobile }}" required>

                <label for="email">Email ID</label>
                <input id="email" name="email" type="email" maxlength="200" value="{{ values.email }}" required>

                <button type="submit">Submit</button>
            </form>
        </section>
        <section aria-labelledby="image-heading">
            <h2 id="image-heading">Demo Image</h2>
            <img src="{{ url_for('registration_image') }}" alt="Vehicle used for the registration demo">
        </section>
    </div>
</main>
</body>
</html>
"""


@lru_cache(maxsize=1)
def banner_blob():
    return BlobClient(
        account_url=os.environ["AZURE_STORAGE_ACCOUNT_URL"],
        container_name=os.environ["AZURE_STORAGE_CONTAINER"],
        blob_name=os.environ["REGISTRATION_IMAGE_BLOB"],
        credential=ManagedIdentityCredential(),
        retry_total=1,
    )


@app.get("/registration-image")
def registration_image():
    try:
        image_bytes = banner_blob().download_blob().readall()
    except (AzureError, KeyError):
        app.logger.exception("Could not read the registration image")
        return "Demo image unavailable.", 503, {"Cache-Control": "no-store"}

    return Response(
        image_bytes,
        mimetype="image/webp",
        headers={"Cache-Control": "no-store"},
    )


def render_page(values, error=None, saved=False):
    return render_template_string(
        PAGE, version=APP_VERSION, values=values, error=error, saved=saved
    )


@app.route("/", methods=["GET", "POST"])
def home():
    fields = {"name": 100, "mobile": 30, "email": 200}
    values = {name: request.form.get(name, "").strip() for name in fields}

    if request.method == "GET":
        return render_page(values, saved=request.args.get("saved") == "1")

    if any(not 1 <= len(values[name]) <= limit for name, limit in fields.items()):
        return render_page(values, error="Complete all three fields within their length limits."), 400

    email = values["email"]
    parts = email.split("@")
    if len(parts) != 2 or not all(parts) or any(char.isspace() for char in email):
        return render_page(values, error="Enter a valid email address."), 400

    try:
        with psycopg.connect(connect_timeout=10) as connection:
            connection.execute(
                "INSERT INTO public.students (name, mobile, email) VALUES (%s, %s, %s)",
                (values["name"], values["mobile"], email),
            )
    except psycopg.Error:
        app.logger.exception("Could not save the registration")
        return render_page(values, error="Could not save the registration. Please try again."), 503

    return redirect(url_for("home", saved="1"), code=303)
