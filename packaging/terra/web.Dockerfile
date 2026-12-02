# terra's webui image built from clodia-app's web/ (clodia-platform#788).
# Build context: the `web/` directory of a clodia-app checkout. It is
# clodia-web's Dockerfile on the Node major clodia-app pins (versions.toml).
FROM node:24.22.3
WORKDIR /app
COPY . .
RUN npm ci
RUN npm run build
EXPOSE 7843
CMD ["npm","run","preview","--","--port","7843","--host","0.0.0.0"]
