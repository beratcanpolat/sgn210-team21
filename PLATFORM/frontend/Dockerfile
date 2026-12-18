FROM node:24-alpine
WORKDIR /app
ARG USER_API_INTERNAL_URL=http://user-api:8000
ENV USER_API_INTERNAL_URL=${USER_API_INTERNAL_URL}
COPY package.json ./
RUN npm install
COPY . .
RUN npm run build
EXPOSE 3000
CMD ["npm", "run", "start"]
