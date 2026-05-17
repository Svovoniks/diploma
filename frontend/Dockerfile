# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS build

WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY . .

ARG VITE_API_BASE=/api
ARG VITE_MEDIAMTX_WEBRTC_BASE=http://localhost:8889
ENV VITE_API_BASE=$VITE_API_BASE
ENV VITE_MEDIAMTX_WEBRTC_BASE=$VITE_MEDIAMTX_WEBRTC_BASE
RUN npm run build

FROM nginx:1.27-alpine

ENV BACKEND_UPSTREAM=http://backend:8000

COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
