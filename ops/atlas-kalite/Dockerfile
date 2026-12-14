FROM python:3.12-slim
WORKDIR /app
RUN mkdir /data && chown 10001:10001 /data
COPY --chown=10001:10001 --chmod=0444 ops/atlas-kalite/server.py ops/atlas-kalite/public_wc.py /app/
COPY --chown=10001:10001 --chmod=0444 geri-bildirim/wc/index.html /app/wc-source.html
COPY --chown=10001:10001 --chmod=0444 assets/logo2.png /app/logo.png
RUN python -c "from pathlib import Path; p=Path('/app/wc-source.html'); s=p.read_text(); assert '/api/wc-feedback' in s and '/assets/logo2.png' in s; Path('/app/wc.html').write_text(s.replace('/api/wc-feedback','/geri-bildirim/wc/submit').replace('/assets/logo2.png','/geri-bildirim/wc/logo.png'))" && chmod 0444 /app/wc.html
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python","server.py"]
