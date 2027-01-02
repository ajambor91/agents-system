FROM node:26-alpine

WORKDIR /usr/src/app

COPY package.json package-lock.json tsconfig.base.json ./
COPY shared/lib/auth/package.json ./shared/lib/auth/
COPY shared/lib/service/package.json ./shared/lib/service/
COPY shared/lib/mongo/package.json ./shared/lib/mongo/
COPY shared/lib/redis/package.json ./shared/lib/redis/
COPY shared/lib/memory/package.json ./shared/lib/memory/
COPY authorization_officium/package.json ./authorization_officium/
COPY mail_ministerium/package.json ./mail_ministerium/
COPY forum_ministerium/package.json ./forum_ministerium/
COPY sync_ministerium/package.json ./sync_ministerium/
COPY silva_rerum_cancellaria/package.json ./silva_rerum_cancellaria/
COPY metrica_regni_cancellaria/package.json ./metrica_regni_cancellaria/

RUN npm install

COPY shared/lib/auth/ ./shared/lib/auth/
COPY shared/lib/service/ ./shared/lib/service/
COPY shared/lib/mongo/ ./shared/lib/mongo/
COPY authorization_officium/ ./authorization_officium/

RUN npm run build -w shared-auth -w shared-service -w shared-mongo -w authorization_officium

WORKDIR /usr/src/app/authorization_officium

# Stays root: it writes the copies, and the services trust only files of root.

CMD ["node", "dist/index.js"]
