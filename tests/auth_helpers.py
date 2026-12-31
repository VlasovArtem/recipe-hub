"""Shared by the tests that need a logged-in client."""


def login(client, username="anna", password="correct horse"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return client


def signup(client, username="anna", password="correct horse"):
    response = client.post("/api/auth/signup", json={"username": username, "password": password})
    if response.status_code == 409:
        return login(client, username, password)
    assert response.status_code == 200, response.text
    return client
