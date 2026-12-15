# -*- coding: utf-8 -*-
"""gunicorn 生产配置。

用法：gunicorn -c gunicorn.conf.py wsgi:app
"""

import os

# 端口：PaaS 通常通过 $PORT 注入；本地/容器默认 8000
bind = "0.0.0.0:%s" % os.environ.get("PORT", "8000")

# 关键：JOB_STORE 是「进程内内存」，必须单进程 + 多线程。
# 若改成多 worker / 多实例，提交任务的进程与轮询进度的进程不同，会 404。
workers = 1
threads = int(os.environ.get("WEB_THREADS", "8"))
worker_class = "gthread"

# InterProScan 提交是同步 HTTP 请求，单个任务可能较久；放宽超时。
timeout = int(os.environ.get("WEB_TIMEOUT", "300"))
graceful_timeout = 30
keepalive = 5

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")

# 位于 nginx / 云平台反向代理之后，信任转发头
forwarded_allow_ips = "*"
