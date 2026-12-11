FROM python:3.12-slim
RUN useradd --system --uid 10001 mahalla
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY *.py ./
USER 10001
CMD ["python", "render_stage.py"]
