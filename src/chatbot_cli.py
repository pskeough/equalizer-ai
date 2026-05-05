"""
Chatbot CLI Module

Responsibility: Provide a terminal-based interface for interacting with
the AI music chatbot. Handles user input/output and orchestrates calls
to the AI pipeline.
"""

import sys
from dotenv import load_dotenv

from src.utils import setup_logger, Config
from src.ai_pipeline import process_chat_message

# Load environment variables
load_dotenv()


class ChatbotCLI:
    """Terminal-based chatbot interface."""

    def __init__(self, config: Config):
        """Initialize the chatbot CLI with configuration."""
        self.config = config
        self.logger = setup_logger(__name__, config.log_level)
        self.session_id = None  # Will be created when conversation starts
        self.logger.info("Chatbot CLI initialized")

    def display_welcome(self) -> None:
        """Display welcome message and instructions."""
        print("\n" + "=" * 60)
        print("           AI MUSIC CHATBOT - TERMINAL INTERFACE")
        print("=" * 60)
        print("\nWelcome! I'm your AI music assistant.")
        print("Ask me about music, EQ settings, or song recommendations.")
        print("\nI'll remember our conversation, so you can ask follow-up")
        print("questions and I'll maintain context!")
        print("\nCommands:")
        print("  - Type your message and press Enter to chat")
        print("  - Type 'history' to view conversation history")
        print("  - Type 'quit' or 'exit' to leave")
        print("  - Press Ctrl+C to force quit")
        print("\n" + "=" * 60 + "\n")

    def run(self) -> None:
        """Main interaction loop."""
        self.display_welcome()

        try:
            while True:
                # Get user input
                try:
                    user_input = input("You: ").strip()
                except EOFError:
                    # Handle Ctrl+D on Unix or Ctrl+Z on Windows
                    print("\n\nGoodbye!")
                    break

                # Check for exit commands
                if user_input.lower() in ['quit', 'exit', 'bye', 'goodbye']:
                    print("\nChatbot: Thanks for chatting! Goodbye!\n")
                    break

                # Check for history command
                if user_input.lower() == 'history':
                    self.display_conversation_history()
                    continue

                # Skip empty input
                if not user_input:
                    continue

                # Process the message
                self.logger.debug(f"Processing user message: {user_input[:50]}...")

                try:
                    # Pass session_id to maintain conversation context
                    response = process_chat_message(user_input, session_id=self.session_id)

                    # Store/update session_id from response
                    if response.get('session_id'):
                        self.session_id = response['session_id']

                    response_text = response.get('response_text', 'Sorry, I encountered an error.')

                    # Display response
                    print(f"\nChatbot: {response_text}\n")

                    # Display context indicators if available
                    metadata = response.get('metadata', {})
                    if metadata.get('conversation_history_used', 0) > 0:
                        self.logger.debug(
                            f"Context: {metadata.get('conversation_history_used')} previous messages, "
                            f"{metadata.get('previous_tags_used')} tags reused"
                        )

                    # Log any actions (future use)
                    if response.get('actions'):
                        self.logger.info(f"Actions suggested: {response['actions']}")

                except Exception as e:
                    self.logger.error(f"Error processing message: {e}", exc_info=True)
                    print(f"\nChatbot: Sorry, I encountered an error processing your message.\n")

        except KeyboardInterrupt:
            print("\n\nChatbot: Interrupted. Goodbye!\n")
            self.logger.info("Chatbot interrupted by user")

        finally:
            self.logger.info("Chatbot CLI session ended")

    def display_conversation_history(self) -> None:
        """Display conversation history for current session."""
        if not self.session_id:
            print("\nNo conversation history yet. Start chatting!\n")
            return

        try:
            from src.conversation_memory import ConversationMemory

            memory = ConversationMemory(
                database_path=self.config.database_path,
                log_level=self.config.log_level
            )

            history = memory.get_conversation_history(self.session_id, limit=10)

            if not history:
                print("\nNo conversation history yet.\n")
                return

            print("\n" + "=" * 60)
            print("CONVERSATION HISTORY")
            print("=" * 60)

            for idx, msg in enumerate(history, 1):
                print(f"\n[{idx}] You: {msg['user_message']}")
                if msg['ai_response']:
                    print(f"    Chatbot: {msg['ai_response']}")
                if msg['extracted_tags']:
                    print(f"    Tags: {', '.join(msg['extracted_tags'][:5])}")

            print("\n" + "=" * 60 + "\n")

        except Exception as e:
            self.logger.error(f"Error displaying history: {e}")
            print("\nCouldn't load conversation history.\n")


if __name__ == '__main__':
    # Initialize configuration
    try:
        config = Config()
    except FileNotFoundError as e:
        print(f"\nError: {e}")
        print("Please ensure config.yaml exists in the project root.\n")
        sys.exit(1)

    # Create and run chatbot
    chatbot = ChatbotCLI(config)
    chatbot.run()
