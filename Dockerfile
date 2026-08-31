# AI Token King · Token Intelligence —— 對外資料表服務
#
# ★ 這個映像檔裡只有對外資料集。內部原稿不在這個 repo，也不在這個容器裡。
#   `public/radar/` 是脫敏產物；產生它的原稿與脫敏規則在內部 repo。
#
# ★ 無第三方依賴，只用 Python 標準庫。runtime 不呼叫任何付費 API——
#   每有人開網頁就打閘道，等於把「看報表」變成「花錢」。
FROM python:3.11-slim
WORKDIR /app
COPY public/ ./public/
COPY data/sources/ ./data/sources/
COPY tools/ ./tools/
ENV REPO_ROOT=/app PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python3", "tools/server.py"]
