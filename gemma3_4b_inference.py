from ollama import chat
from ollama import ChatResponse

# response: ChatResponse = chat(model='gemma3', messages=[
#   {
#     'role': 'user',
#     'content': 'Why is the sky blue?',
#   },
# ])
# print(response['message']['content'])
# # or access fields directly from the response object
# print(response.message.content)

from ollama import chat

messages = [
  {
    'role': 'user',
    'content': 'Why is the sky blue?',
  },
]

for part in chat('phi4:latest', messages=messages, stream=True):
  print(part['message']['content'], end='', flush=True)