FROM node:20-alpine

WORKDIR /usr/src/app

COPY package.json package-lock.json tsconfig.base.json ./
COPY shared/lib/auth/package.json ./shared/lib/auth/
COPY shared/lib/service/package.json ./shared/lib/service/
COPY app-office/package.json ./app-office/
COPY app-data/package.json ./app-data/
COPY app-comm/package.json ./app-comm/
COPY app-sync/package.json ./app-sync/

RUN npm install

COPY shared/lib/auth/ ./shared/lib/auth/
COPY shared/lib/service/ ./shared/lib/service/
COPY app-comm/ ./app-comm/

RUN npm run build -w shared-auth -w shared-service -w app-comm

WORKDIR /usr/src/app/app-comm

USER node

CMD ["node", "dist/index.js"]
