# Image service conversation (Spring Boot). Build context là thư mục này:
#   docker build -f conversation_service/Dockerfile -t derma-conversation conversation_service
FROM eclipse-temurin:21-jdk AS build
WORKDIR /build
COPY .mvn .mvn
COPY mvnw pom.xml ./
RUN chmod +x mvnw && ./mvnw -q -B dependency:go-offline
COPY src src
RUN ./mvnw -q -B -DskipTests package

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /build/target/conversation-*.jar app.jar
EXPOSE 3052
ENTRYPOINT ["java", "-jar", "app.jar"]
