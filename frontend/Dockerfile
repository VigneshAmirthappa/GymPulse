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
# Where the API is. On Cloud Run: http://127.0.0.1:8000, because both containers run side by side
ENV API_URL=http://api:8000
# nginx fills in API_URL when it starts, for every file in the templates folder
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /code/dist/gympulse/browser /usr/share/nginx/html

EXPOSE 80
