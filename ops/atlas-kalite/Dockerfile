FROM python:3.12-slim
WORKDIR /app
RUN mkdir /data && chown 10001:10001 /data
COPY --chown=10001:10001 --chmod=0444 server.py /app/server.py
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python","server.py"]
