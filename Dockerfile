FROM node:22-bookworm-slim
WORKDIR /project
COPY package.json package-lock.json .
RUN npm ci
COPY frontend frontend
COPY examples examples
COPY playwright.config.ts tsconfig.json .
COPY evaluations evaluations
CMD ["npm","run","serve"]
