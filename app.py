from bot_core import BotConfig, create_bot_app


app, server = create_bot_app(BotConfig(bot_name="MCal AI Assistant"))


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=8050)
