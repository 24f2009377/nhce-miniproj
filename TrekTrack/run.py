from app import create_app

app = create_app()


if __name__ == "__main__":
    # Local demo only. Use a production WSGI server and HTTPS for deployment.
    app.run(debug=False)
