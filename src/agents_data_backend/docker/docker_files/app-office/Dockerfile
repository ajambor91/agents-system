FROM node:20-alpine

WORKDIR /usr/src/app

COPY package.json package-lock.json tsconfig.base.json ./
COPY shared-auth/package.json ./shared-auth/
COPY shared-service/package.json ./shared-service/
COPY app-office/package.json ./app-office/
COPY app-data/package.json ./app-data/
COPY app-comm/package.json ./app-comm/
COPY app-sync/package.json ./app-sync/

RUN npm install

COPY shared-auth/ ./shared-auth/
COPY shared-service/ ./shared-service/
COPY app-office/ ./app-office/

RUN npm run build -w shared-auth -w shared-service -w app-office

WORKDIR /usr/src/app/app-office

# Stays root: it writes the copies, and the services trust only files of root.

CMD ["node", "dist/index.js"]
