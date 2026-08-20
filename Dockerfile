FROM python:3.11-slim
WORKDIR /app
COPY requiremts.txt .
RUN pip install --no-cache-dir -r requiremts.txt
COPY bot.py .
CMD ["python","bot.py"]