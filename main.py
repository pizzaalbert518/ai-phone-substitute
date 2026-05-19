from assistant import VoiceAssistant
from config import load_settings
from triggers.enter_key import EnterKeyTrigger


def main() -> None:
    settings = load_settings()
    assistant = VoiceAssistant(settings=settings, trigger=EnterKeyTrigger())
    assistant.run_loop()


if __name__ == "__main__":
    main()
