FROM node:26-alpine

WORKDIR /usr/src/app

COPY package.json package-lock.json tsconfig.base.json ./
COPY shared/lib/auth/package.json ./shared/lib/auth/
COPY shared/lib/service/package.json ./shared/lib/service/
COPY shared/lib/mongo/package.json ./shared/lib/mongo/
COPY shared/lib/redis/package.json ./shared/lib/redis/
COPY app-office/package.json ./app-office/
COPY app-data/package.json ./app-data/
COPY app-comm/package.json ./app-comm/
COPY app-sync/package.json ./app-sync/
COPY silva_rerum/package.json ./silva_rerum/

RUN npm install

COPY shared/lib/auth/ ./shared/lib/auth/
COPY shared/lib/service/ ./shared/lib/service/
COPY shared/lib/mongo/ ./shared/lib/mongo/
COPY app-office/ ./app-office/

RUN npm run build -w shared-auth -w shared-service -w shared-mongo -w app-office

WORKDIR /usr/src/app/app-office

# Stays root: it writes the copies, and the services trust only files of root.

CMD ["node", "dist/index.js"]
