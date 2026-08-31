# AI Token King · Token Intelligence —— 儀表板服務
#
# ★ 從 repo 根建置。服務的內容全部來自 data/，若只 COPY tools/，
#   它就沒有東西可讀，只能自己存一份——而那正是治理鐵律禁止的第二個事實來源。
#
# ★ 無第三方依賴，只用 Python 標準庫。runtime 不呼叫任何付費 API。
FROM python:3.11-slim
WORKDIR /app
COPY data/ ./data/
COPY tools/ ./tools/
ENV REPO_ROOT=/app PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python3", "tools/server.py"]
