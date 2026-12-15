FROM node:24-alpine
WORKDIR /app
COPY package*.json .
RUN --mount=type=secret,id=ca if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; npm ci
COPY . .
ENV API_TARGET=http://api:8000
CMD ["npm","run","dev","--","--host","0.0.0.0"]
