# -*- coding: utf-8 -*-
"""WSGI 入口，供 gunicorn / uWSGI / 云平台调用：gunicorn wsgi:app"""

from app import app

if __name__ == "__main__":
    # 仅用于本地调试；生产请用 gunicorn -c gunicorn.conf.py wsgi:app
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
