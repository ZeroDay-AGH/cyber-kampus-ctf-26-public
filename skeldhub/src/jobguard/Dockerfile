FROM golang:1.27.3-alpine3.24 AS build
WORKDIR /src
COPY go.mod main.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /jobguard .

FROM scratch
COPY --from=build /jobguard /jobguard
EXPOSE 2375
ENTRYPOINT ["/jobguard"]
