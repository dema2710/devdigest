FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .

ENV VITE_API_PROXY_TARGET=http://backend:8000

EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host=0.0.0.0", "--port=5173"]
