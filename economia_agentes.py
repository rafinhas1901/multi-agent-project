
import os
from typing import Literal

from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from langchain_core.messages import HumanMessage
from langgraph.graph import MessagesState
from langgraph.prebuilt import create_react_agent
from tools import tavily_tool, python_repl_tool
from prompts import make_system_prompt, router_prompt, weather_prompt, economy_prompt

# Configuração do modelo e API, como nos outros arquivos
TOKEN = os.environ.get("GITHUB_TOKEN")
if not TOKEN:
    raise ValueError("Variável de ambiente GITHUB_TOKEN não definida!")
ENDPOINT = "https://models.github.ai/inference"
MODEL = "openai/gpt-4o-mini"

llm = ChatOpenAI(
    model=MODEL,
    base_url=ENDPOINT,
    api_key=TOKEN,
)

# Definição dos Agentes
# Agente Roteador: Classifica a pergunta do usuário
router_agent = create_react_agent(llm, tools=[], prompt=make_system_prompt(router_prompt))

# Agente de Clima: Responde sobre o tempo usando busca na web
weather_agent = create_react_agent(llm, tools=[tavily_tool], prompt=make_system_prompt(weather_prompt))

# Agente de Economia: Responde sobre economia e cria gráficos
economy_agent = create_react_agent(llm, tools=[tavily_tool, python_repl_tool], prompt=make_system_prompt(economy_prompt))

# Nós do Grafo
def route_question(state: MessagesState):
    """Nó de entrada condicional que roteia a tarefa para o agente especialista correto."""
    messages = state["messages"]
    last_message = messages[-1]

    # Chama o agente roteador com a pergunta do usuário
    router_result = router_agent.invoke({"messages": [last_message]})
    decision = router_result["messages"][-1].content.lower()

    print(f"Decisão do Roteador: {decision}")

    if "clima" in decision:
        return "clima"
    else:
        return "economia"

def weather_node(state: MessagesState):
    """Nó que executa o agente de clima."""
    result = weather_agent.invoke(state)
    return {"messages": result["messages"]}

def economy_node(state: MessagesState):
    """Nó que executa o agente de economia."""
    result = economy_agent.invoke(state)
    return {"messages": result["messages"]}

# Construção do Grafo
workflow = StateGraph(MessagesState)

# Adiciona os nós ao grafo
workflow.add_node("clima", weather_node)
workflow.add_node("economia", economy_node)

# Define o ponto de entrada condicional
workflow.set_conditional_entry_point(
    route_question,
    {
        "clima": "clima",
        "economia": "economia",
    },
)

workflow.add_edge("clima", END)
workflow.add_edge("economia", END)

# Compila o grafo
graph = workflow.compile()

def format_and_print_step(event: dict, step: int):
    """Formats and prints a single step of the graph execution."""
    
    # Pega o nome do nó que acabou de ser executado
    node_name = list(event.keys())[0]

    if node_name == "__end__":
        print("\n--- FIM DA EXECUÇÃO ---")
        return

    print(f"\n--- PASSO {step}: Executando nó '{node_name}' ---")
    
    messages = event[node_name].get("messages", [])
    if not messages:
        print("Nenhuma mensagem nova neste passo.")
        return

    # A mensagem mais recente é a última da lista
    last_message = messages[-1]
    msg_type = last_message.__class__.__name__
    
    print(f"  [Tipo de Mensagem Gerada]: {msg_type}")

    if msg_type == "HumanMessage":
        print(f"  [Conteúdo]: {last_message.content}")
    
    elif msg_type == "AIMessage":
        if last_message.content:
            print(f"  [Conteúdo da Resposta]: {last_message.content}")
        
        # Verifica se a IA decidiu usar uma ferramenta
        if hasattr(last_message, 'tool_calls') and last_message.tool_calls:
            print("  [Solicitação de Ferramenta]:")
            for tool_call in last_message.tool_calls:
                print(f"    - Ferramenta: {tool_call['name']}")
                print(f"    - Argumentos: {tool_call['args']}")
    
    elif msg_type == "ToolMessage":
        print(f"  [Nome da Ferramenta]: {last_message.name}")
        print("  [Resultado da Ferramenta]:")
        
        # Tenta formatar o resultado se for um JSON para melhor legibilidade
        try:
            import json
            tool_output = json.loads(last_message.content)
            print(json.dumps(tool_output, indent=2, ensure_ascii=False))
        except (json.JSONDecodeError, TypeError):
            print(last_message.content)
    else:
        print(f"  [Conteúdo]: {last_message.content}")

def log_step(event: dict, log_file):
    """Logs the raw event to the log file."""
    import pprint
    log_file.write(pprint.pformat(event))
    log_file.write("\n---\n")

def main(user_query: str):
    """Função principal para executar o grafo com a pergunta do usuário."""
    import os
    log_file_path = os.path.abspath("log.txt")
    
    with open(log_file_path, "a", encoding="utf-8") as log_file:
        log_file.write(f"--- INÍCIO DA EXECUÇÃO PARA: '{user_query}' ---\n")
        
        events = graph.stream(
            {"messages": [HumanMessage(content=user_query)]},
            {"recursion_limit": 15},
        )
        print(f"Executando para a pergunta: '{user_query}'")
        
        step = 1
        for s in events:
            format_and_print_step(s, step)
            log_step(s, log_file)
            step += 1
            
        log_file.write(f"--- FIM DA EXECUÇÃO ---\n\n")

    print(f"\nPara mais detalhes, verifique o arquivo de log: {log_file_path}")

if __name__ == "__main__":
    # Pergunta sobre clima
    main("Qual a previsão do tempo para Curitiba amanhã?")

    print("\n" + "="*40 + "\n")

    # Pergunta sobre economia com gráfico
    main("Qual foi o PIB do Brasil nos últimos 3 anos? Crie um gráfico de barras e salve como 'pib_brasil.png'.")
