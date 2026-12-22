FROM python:3.12-slim AS api
WORKDIR /srv/copilot/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 COPILOT_ENV=production
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && install -d -m 0700 -o 10001 -g 10001 /var/lib/copilot
COPY backend/app/*.py ./app/
COPY backend/app/agent/*.py backend/app/agent/handbook.md ./app/agent/
COPY backend/app/flow/*.py ./app/flow/
USER 10001:10001
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1", "--no-access-log"]

FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.ts ./
COPY frontend/src/ ./src/
ARG VITE_COMPANY_NAME
ARG VITE_ERP_URL
# 시연 전용 동적 import 두 개는 빌드 시 빈 모듈로 연결한다. 녹화 자료는 internal 전용 Vite 설정에서 제외한다.
RUN test ! -e src/mock && test ! -e src/ShowcaseLogin.tsx && test ! -e src/SemiconductorView.tsx \
    && printf 'export default function Disabled(){ return null }\n' > src/ShowcaseLogin.tsx \
    && cp src/ShowcaseLogin.tsx src/SemiconductorView.tsx \
    && VITE_API_URL=/api ./node_modules/.bin/vite build --mode internal --outDir dist-internal \
    && test ! -e dist-internal/demo \
    && grep -q 'erp-internal-session' dist-internal/assets/index-*.js \
    && ! grep -Eq 'erp-showcase-session|erp-copilot-session' dist-internal/assets/index-*.js

FROM api AS check
COPY scripts/check_internal.py /srv/copilot/scripts/check_internal.py
COPY --from=ui /ui/dist-internal/ /srv/ui/
ENTRYPOINT ["python", "/srv/copilot/scripts/check_internal.py", "--frontend", "/srv/ui"]
CMD []

FROM nginx:1.28-alpine AS web
COPY deploy/internal/nginx.conf /etc/nginx/nginx.conf
COPY --from=ui /ui/dist-internal/ /srv/ui/
USER nginx
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
