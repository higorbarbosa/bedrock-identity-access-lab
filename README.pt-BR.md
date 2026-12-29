# Hands-on | Acesso federado ao Amazon Bedrock com Amazon Cognito, tags de sessão do IAM e CloudTrail

[English](README.md) · **AccessDesk** · AIP-C01 · Task 2.3 · Skill 2.3.3

Um assistente interno costuma começar com uma tarefa simples. Antes de responder a um colega, alguém precisa localizar uma regra em um documento e resumir o que ela diz. Quando várias equipes passam a usar o mesmo assistente, a resposta também depende de quem fez a pergunta.

## Conhecendo o AccessDesk

O AccessDesk é um assistente interno que consulta documentos da empresa para responder a dúvidas dos funcionários. Duas pessoas podem entrar na mesma aplicação e ter acesso a conteúdos diferentes.

Carlos precisa saber o prazo para escalar um chamado prioritário. Ana consulta o limite de reembolso de cursos. Lia supervisiona as duas equipes. O que deve acontecer se Carlos selecionar a coleção de RH?

Vamos executar dez consultas e seguir uma delas desde o login até a resposta. Duas tentativas devolvem HTTP 403, mas só uma chega ao Bedrock. Os registros vão mostrar onde cada tentativa foi interrompida.

#### Conhecendo a estrutura do projeto

📂 **bedrock-identity-access-lab/**<br>
├─ 📄 [`tests.py`](tests.py) — testes locais<br>
├─ 📄 [`stack.py`](stack.py) — define funções e pools<br>
└─ 📄 [`worker.py`](worker.py) — identifica quem fez a chamada

☁️ **O que vamos criar na AWS?**

A implantação começa com `lab.py deploy`. Os pools do Cognito e as funções IAM fornecem credenciais temporárias. O API Gateway autentica as chamadas e a Lambda consulta o DynamoDB para verificar o acesso.

**30–45 minutos · us-east-1 · laboratório independente.** O cliente Python faz as chamadas reais no CloudShell. O painel HTML interativo permite explorar os resultados offline. Para estudar sem custos, baixe o repositório, execute `python3 dashboard.py sample.json` na raiz e abra `accessdesk.html`.

![Os dez testes incluem quatro resumos e seis recusas esperadas.](images/shot1.png)

*Os dez testes incluem quatro resumos e seis recusas esperadas.*

## Arquitetura · Acesso federado à API e recuperação com tags de sessão

![Fluxo do AccessDesk no norte da Virgínia. Os números correspondem às etapas abaixo.](architecture/flow-pt.png)

*Fluxo do AccessDesk no norte da Virgínia. Os números correspondem às etapas abaixo.*

1. **Autenticar.** O [lab.py](lab.py) autentica um usuário fictício no User Pool do Cognito. O [Identity Pool](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-integrating-user-pools-with-identity-pools.html) troca o token de identidade por credenciais temporárias da AWS. O acesso anônimo fica desativado.
2. **Assinar a chamada.** O cliente roda no CloudShell. A função federada Caller só pode chamar a rota POST criada no lab. O API Gateway valida a assinatura SigV4 com `AWS_IAM`.
3. **Identificar o usuário.** A [Lambda](worker.py) recebe o identificador do Cognito pelo contexto do API Gateway e busca o departamento no DynamoDB. O administrador cadastrou essa associação no deploy. O cliente escolhe a coleção, mas não pode definir seu próprio departamento.
4. **Definir as permissões.** A Lambda assume a função Staff ou Director via AWS STS por 15 minutos. A função define os modelos permitidos (RBAC). A tag de sessão com o departamento leva o atributo que controla o acesso aos dados (ABAC).
5. **Recuperar.** A sessão assumida lê um documento pela chave de partição exata. Para Staff, a chave deve coincidir com a tag. Director pode ler as duas coleções. Se a leitura falhar, o fluxo termina aqui.
6. **Resumir.** A Lambda envia o documento ao Nova via Converse. A função só permite `bedrock:InvokeModel` com a versão exigida do Guardrail.
7. **Auditar.** A Lambda registra metadados da decisão no CloudWatch Logs. O CloudTrail registra a chamada ao Bedrock. Cruze o nome da sessão com o ID da requisição.

<details><summary>Diagrama em texto</summary>

```mermaid
flowchart LR
 C[CloudShell] <-->|1| P[Cognito]
 C -->|2 SigV4| A[API Gateway]
 A -->|3| L[Lambda]
 L -->|4| S[STS]
 L -->|5| D[DynamoDB]
 L -->|6| B[Bedrock]
 B -->|7| T[CloudTrail]
 L --> W[CloudWatch Logs]
```
</details>

## Pré-requisitos

- [ ] Entre em uma conta de testes e escolha **US East (N. Virginia)**. Abra o **CloudShell** padrão na barra do console. Mantenha a sessão nessa região. Git, Python 3, boto3, jq e AWS CLI já vêm instalados.
- [ ] Em **Amazon Bedrock → Model catalog**, confira o acesso regional ao Nova Micro e ao Nova Pro. Revise o [gerador do template](stack.py) com o administrador. Você precisa criar e remover os recursos do diagrama, criar e passar funções IAM, administrar os usuários de teste, gravar na tabela, consultar logs e executar `cloudtrail:LookupEvents`.
- [ ] Use apenas dados fictícios. Você pode começar sem um provedor de identidade externo e sem executar outro lab.

**Custo · dezembro de 2026, us-east-1.** Estime menos de US$ 1 para uma execução curta nesse volume, sem impostos ou recursos externos ao lab. Os quatro resumos consumiram 158 tokens de entrada e 108 de saída. Há cobrança potencial por [modelos e Guardrails](https://aws.amazon.com/bedrock/pricing/), [Cognito](https://aws.amazon.com/cognito/pricing/), chamadas, processamento, armazenamento e logs. A estimativa não limita os gastos. Exclua a stack mesmo se um teste falhar.

## Passo a passo

### 1. Crie o ambiente de testes

```bash
git clone https://github.com/higorbarbosa/bedrock-identity-access-lab.git ad233
cd ad233
ls -1
```

Confira se a listagem inclui `tests.py`. Se faltar, confira a pasta com `pwd` antes de continuar.

```bash
python3 tests.py -v
python3 -u lab.py deploy
```

Espere cinco testes locais. O script cria uma stack chamada `accessdesk-xxxxxxxx`. Em **CloudFormation → Stacks → Events**, aguarde `CREATE_COMPLETE` e os três IDs no CloudShell. A opção `CAPABILITY_NAMED_IAM` reconhece a criação das duas funções com nome definido. O script gera senhas aleatórias e grava o arquivo `.passwords` com acesso restrito. Mantenha esse arquivo e `.accessdesk` em sigilo.

![Cada usuário recebe uma identidade distinta no Cognito.](images/aws2.png)

*Cada usuário recebe uma identidade distinta no Cognito.*

### 2. Execute a matriz de autorização

```bash
python3 -u lab.py run
```

Aguarde `10 of 10 passed`. PASS indica que o resultado correspondeu ao esperado, inclusive nas recusas. Uma nova execução sobrescreve `results.json`. Guarde as evidências antes de repetir.

![O terminal mostra o código HTTP e a decisão de cada chamada.](images/aws3.png)

*O terminal mostra o código HTTP e a decisão de cada chamada.*

```bash
python3 lab.py audit
python3 dashboard.py
realpath accessdesk.html
```

O CloudTrail pode levar alguns minutos. Se aparecerem menos de seis eventos, repita esses três comandos mais tarde. No CloudShell, escolha **Actions → Download file**, cole o caminho absoluto do HTML e abra o arquivo baixado. Selecione uma linha ou clique em **Next**. O painel reúne os resultados dos três usuários e deve ficar com o responsável pelo teste.

### 3. Acompanhe Carlos até o primeiro resumo

![A chamada sem assinatura recebe HTTP 403 no API Gateway. Não há identificador de execução da Lambda.](images/shot2.png)

*A chamada sem assinatura recebe HTTP 403 no API Gateway. Não há identificador de execução da Lambda.*

Selecione **Support summary**. Carlos consulta o procedimento de Suporte com o Nova Micro e a versão 1 do Guardrail. Confira os dois prazos. Inverter os valores mudaria a rotina de escalonamento mesmo que todos os controles de acesso funcionassem.

![Confirme o recebimento em até 15 minutos e escale após 30 minutos.](images/shot3.png)

*Confirme o recebimento em até 15 minutos e escale após 30 minutos.*

```bash
jq '.[1] | {identity,department,payload,document,answer}' results.json
```

![O cliente escolheu a coleção. O servidor identificou o departamento.](images/aws4.png)

*O cliente escolheu a coleção. O servidor identificou o departamento.*

### 4. Mude apenas a coleção

Abra **Cross-department read**. Mantenha o usuário e o modelo. A [condição do DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/specifying-conditions.html) compara a chave de partição com `${aws:PrincipalTag/department}`. A sessão de Carlos continua marcada como Support.

```bash
STACK=$(cut -d/ -f2 .accessdesk)
aws iam get-role-policy --role-name "$STACK-Staff" --policy-name AccessDesk --query 'PolicyDocument.Statement[0].Condition'
```

![Null exige a presença de LeadingKeys. Todas as chaves precisam coincidir com o departamento.](images/aws15.png)

*Null exige a presença de LeadingKeys. Todas as chaves precisam coincidir com o departamento.*

![Carlos solicita RH. O DynamoDB bloqueia a leitura antes da inferência.](images/shot4.png)

*Carlos solicita RH. O DynamoDB bloqueia a leitura antes da inferência.*

![Ana recupera a política de RH pela mesma rota.](images/shot5.png)

*Ana recupera a política de RH pela mesma rota.*

![Ana também não consegue consultar o procedimento de Suporte.](images/shot6.png)

*Ana também não consegue consultar o procedimento de Suporte.*

```bash
jq '.[2,4] | {department,scope,documents,inference,decision}' results.json
```

![As duas recusas mostram zero documentos e SKIPPED.](images/aws5.png)

*As duas recusas mostram zero documentos e SKIPPED.*

![Compare a chave solicitada com o departamento de cada sessão.](images/shot12.png)

*Compare a chave solicitada com o departamento de cada sessão.*

### 5. Diferencie a permissão do modelo da exigência do Guardrail

Volte à consulta bem-sucedida de Carlos. Selecione **Restricted model** para ver o que muda ao trocar Micro por Pro. Depois, compare a consulta de Ana com **Missing guardrail**. Dessa vez, o modelo permanece o mesmo. A [condição do Guardrail](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-permissions-id.html) exige a versão 1 na chamada. A função não tem outra permissão que autorize essa ação.

![Carlos recuperou o procedimento, mas Staff não pode invocar o Nova Pro.](images/shot7.png)

*Carlos recuperou o procedimento, mas Staff não pode invocar o Nova Pro.*

![Ana escolheu um modelo permitido e omitiu o Guardrail obrigatório.](images/shot8.png)

*Ana escolheu um modelo permitido e omitiu o Guardrail obrigatório.*

```bash
jq '.[5,6] | {user,payload,documents,error}' results.json
```

![As duas chamadas recuperaram um documento e retornaram AccessDeniedException.](images/aws6.png)

*As duas chamadas recuperaram um documento e retornaram AccessDeniedException.*

O teste verifica a autorização do IAM. O filtro HATE está em HIGH na entrada e na saída. Os documentos benignos não medem a qualidade da detecção. Revise as demais políticas antes de depender de uma permissão condicional em produção.

![Leia as colunas de modelo e Guardrail em conjunto para explicar o resultado.](images/shot13.png)

*Leia as colunas de modelo e Guardrail em conjunto para explicar o resultado.*

### 6. Confira a origem da identidade e o acesso da diretoria

Abra **Forged department**. O cliente incluiu um departamento adicional. A Lambda aceita apenas scope, model e guard. O corpo inválido gera HTTP 400. A aplicação criou um identificador de rastreamento, mas não assumiu uma função de dados para essa consulta.

![O servidor rejeita o campo extra antes de ler a política interna.](images/shot9.png)

*O servidor rejeita o campo extra antes de ler a política interna.*

```bash
jq '.[7] | {department,payload,status,decision}' results.json
```

![Compare Support no perfil com HR no corpo enviado.](images/aws7.png)

*Compare Support no perfil com HR no corpo enviado.*

Lia faz parte da diretoria. A função Director permite explicitamente as duas chaves e os dois modelos. A política de confiança exige a tag Executive. A Lambda é um componente de confiança neste desenho. Ela pode ler a tabela inteira e escolher uma função. Se comprometida, poderia abusar dessa permissão. Em produção, separe o cadastro de identidades e restrinja como as sessões recebem seus atributos.

![Lia resume o documento de Suporte com o Nova Pro.](images/shot10.png)

*Lia resume o documento de Suporte com o Nova Pro.*

![O mesmo perfil executivo consulta a coleção de RH.](images/shot11.png)

*O mesmo perfil executivo consulta a coleção de RH.*

![Os dois resumos preservaram os prazos do Suporte.](images/shot14.png)

*Os dois resumos preservaram os prazos do Suporte.*

![Ambos mantiveram US$ 750 anuais e 45 dias para enviar recibos. Duas amostras são insuficientes para avaliar a qualidade dos modelos.](images/shot15.png)

*Ambos mantiveram US$ 750 anuais e 45 dias para enviar recibos. Duas amostras são insuficientes para avaliar a qualidade dos modelos.*

### 7. Rastreie uma inferência entre os serviços

```bash
python3 lab.py audit
TRACE=$(jq -r '.[1].trace' results.json)
aws logs tail "/aws/lambda/$STACK" --since 1h --format short | grep "$TRACE"
```

![O CloudTrail identificou quatro chamadas Converse bem-sucedidas e duas tentativas negadas.](images/aws16.png)

*O CloudTrail identificou quatro chamadas Converse bem-sucedidas e duas tentativas negadas.*

![O log da Lambda relaciona a identidade do Cognito à sessão e ao ID da requisição.](images/aws17.png)

*O log da Lambda relaciona a identidade do Cognito à sessão e ao ID da requisição.*

Em **CloudTrail → Event history**, filtre por **Event name → Converse** em us-east-1. Abra um evento e compare `requestID` e o final de `userIdentity.arn` com o log. O ID do evento identifica o registro da auditoria. O nome exibido no painel vem do cliente de teste. O CloudTrail registra a função assumida.

![Seis chamadas chegaram ao Bedrock. As outras quatro pararam antes.](images/shot16.png)

*Seis chamadas chegaram ao Bedrock. As outras quatro pararam antes.*

![Comece pela sessão da consulta autorizada de Carlos.](images/shot17.png)

*Comece pela sessão da consulta autorizada de Carlos.*

![A consulta de Ana tem sessão e ID de requisição próprios.](images/shot18.png)

*A consulta de Ana tem sessão e ID de requisição próprios.*

![A tentativa de usar um modelo restrito também gera evento.](images/shot19.png)

*A tentativa de usar um modelo restrito também gera evento.*

![A omissão do Guardrail gera um evento separado para Ana.](images/shot20.png)

*A omissão do Guardrail gera um evento separado para Ana.*

![Siga a primeira sessão de Lia até a resposta do Suporte.](images/shot21.png)

*Siga a primeira sessão de Lia até a resposta do Suporte.*

![A segunda chamada usa a mesma identidade do Cognito e outra sessão STS.](images/shot22.png)

*A segunda chamada usa a mesma identidade do Cognito e outra sessão STS.*

Os [eventos de gerenciamento do Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-using-cloudtrail.html) ficam no histórico regional por 90 dias. O script consulta até 200 eventos do Bedrock nas últimas duas horas. O lab não cria uma trilha nem um arquivo imutável. Para retenção prolongada, avalie uma trilha própria, S3 Object Lock e acesso restrito aos logs.

### Interface local opcional

Em um computador privativo com Python 3.9 ou superior, abra a raiz do repositório e execute `python3 app.py`. Acesse [AccessDesk](http://127.0.0.1:8765/). Escolha **carlos → Support → micro**, marque **Guardrail v1** e clique em **Run scenario**. Troque apenas a coleção para **HR**. O modo offline lê [sample.json](sample.json) e avisa quando a combinação não foi gravada.

Para testar combinações novas com cobrança, faça todo o procedimento desde o passo 1 **localmente**, em vez de usar o CloudShell. Instale [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html), Git, jq e Python 3.11. Configure [acesso temporário](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html) com `aws configure sso`, selecione o perfil com `export AWS_PROFILE=seu-perfil` e use `aws sso login`. Confira `aws --version`, `aws sts get-caller-identity` e defina `export AWS_DEFAULT_REGION=us-east-1`. No macOS ou Linux, antes do deploy, execute `python3 -m venv .venv`, `source .venv/bin/activate` e `python3 -m pip install -U boto3`.

Após o deploy local, rode `python3 app.py --live`. O servidor usa as senhas dos três perfis fictícios no computador do operador. Cada envio faz login no Cognito e assina a requisição à API. Há um limite de dez envios por processo. Não compartilhe a porta nem os arquivos. Encerre com Ctrl+C antes da limpeza. As consultas avulsas ficam fora do relatório dos dez testes.

### 8. Remova o ambiente

```bash
python3 -u lab.py destroy
test ! -e .passwords && test ! -e .accessdesk && echo "Local credentials and stack pointer removed"
```

![Aguarde DELETE_COMPLETE antes de fechar o CloudShell.](images/aws19.png)

*Aguarde DELETE_COMPLETE antes de fechar o CloudShell.*

![Confirme que os dois arquivos locais de estado foram removidos.](images/aws20.png)

*Confirme que os dois arquivos locais de estado foram removidos.*

Confirme em **CloudFormation → Stacks → Deleted**. A stack inclui o grupo de logs, usuários, API, funções, tabela, Guardrail e Lambda. Apague o HTML e os resultados locais ao terminar. Se perder o arquivo de estado, confira o nome exato da stack e a região antes de selecionar **Delete** no console.

## Solução de problemas

- **Rollback da stack.** Execute `python3 lab.py events` e localize no CloudFormation o primeiro recurso que falhou. Confira as permissões com o administrador e execute destroy antes de recriar o ambiente.
- **403 inesperado.** Confira a chamada sem assinatura separadamente. Para uma requisição assinada, revise a função, a disponibilidade regional do modelo, o ARN e a versão do Guardrail. O código 403 sozinho não identifica a política responsável.
- **Evento ausente.** Aguarde a entrega, confira a janela de tempo e a permissão de consulta no CloudTrail. Execute audit e gere o HTML novamente sem repetir as inferências.

## Dicas para o exame · Skill 2.3.3

- Para acesso de funcionários a várias contas AWS, considere o IAM Identity Center. Aqui o Cognito atende usuários da aplicação. Um provedor corporativo poderia usar SAML ou OIDC. Neste lab, os usuários são locais do User Pool e a federação troca seus tokens de identidade por sessões temporárias da AWS.
- Quando a questão exigir isolamento entre departamentos, autorize a recuperação antes de montar o prompt. A consulta por chave exata é uma forma simples de geração aumentada por recuperação (RAG), sem embeddings ou banco vetorial.
- Diferencie a auditoria de chamadas do registro de prompts e respostas. Confira a configuração de logs de invocação do modelo antes de trabalhar com dados sensíveis.

## Resumo

Carlos e Ana conseguiram resumir os documentos das próprias equipes. Lia consultou as duas coleções. A diferença mais útil apareceu em duas recusas. A leitura bloqueada retornou zero documentos. Já a chamada negada pelo Bedrock deixou um evento Converse e nenhuma resposta gerada.
