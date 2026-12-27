# Step 1: build the Angular app
FROM node:24-alpine AS build
WORKDIR /code

# Install packages first, so Docker can reuse this layer when only the code changes.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# Step 2: a small web server (nginx) that only has the finished files
FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /code/dist/gympulse/browser /usr/share/nginx/html

EXPOSE 80
