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
COPY silva_rerum/ ./silva_rerum/

RUN npm run build -w shared-auth -w shared-service -w shared-mongo -w silva_rerum

WORKDIR /usr/src/app/silva_rerum

USER node

CMD ["node", "dist/index.js"]
