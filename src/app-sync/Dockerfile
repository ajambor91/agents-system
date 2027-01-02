FROM node:26-alpine

WORKDIR /usr/src/app

COPY package.json package-lock.json ./
COPY shared/lib/auth/package.json ./shared/lib/auth/
COPY shared/lib/service/package.json ./shared/lib/service/
COPY shared/lib/mongo/package.json ./shared/lib/mongo/
COPY shared/lib/redis/package.json ./shared/lib/redis/
COPY app-office/package.json ./app-office/
COPY app-data/package.json ./app-data/
COPY app-comm/package.json ./app-comm/
COPY app-sync/package.json ./app-sync/
COPY silva_rerum/package.json ./silva_rerum/
COPY tsconfig.base.json ./

RUN npm install

COPY app-sync/ ./app-sync/

WORKDIR /usr/src/app/app-sync

RUN npm run build

CMD ["npm", "start"]
