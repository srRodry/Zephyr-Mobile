# Zephyr Mobile · validação da atualização

Base de comparação completa em `60b54ef9e` (research/xenolith-refinements).
Preservar pacote Research, dados, assinatura, perfil, resolução e versão do Turnip.

## O que orientou as alterações

- [Xenolith d315f3d5](https://github.com/dfdx047/Xenolith/tree/d315f3d5) — navegação lateral, filtros e ficha do jogo na mesma tela. O Zephyr conserva o seu carrossel circular e seus temas. A animação de entrada termina em 650 ms para evitar redesenho contínuo do fundo.
- [Xendroid+ 8b1919d36](https://github.com/phforner0/Xendroid-Plus/tree/8b1919d36) — escritas PM4 repetidas. Aqui a comparação de floats é limitada a 64 palavras por lote, mantém bits de NaN e zero com sinal, preserva a cópia em massa para lotes maiores e usa uma máscara de 32 slots para fetch. O custo de comparar pode superar a economia se todos os valores mudarem.
- [X360 Mobile 0.6.7](https://github.com/Ashnar2602/X360-Mobile---OFFICIAL/releases) — conferir paridade entre toque e controle, inclusive com fontes ampliadas.
- [XDroid360 0.1.4](https://github.com/udarmolota/XDroid360/releases) — conferir driver real e separar cache frio de quente. A recompilação específica para jogos desse projeto não demonstra desempenho de um JIT genérico.

## Experimento no Edge 30 Ultra

1. Registrar o driver informado na última sessão, o jogo, a cena, o preset, a temperatura inicial e o estado térmico. Comparar Army of Two TDC na mesma missão e Forza Horizon 2 no mesmo trajeto. Reservar uma sessão de BO2 para conferir áudio.
2. Aquecer o cache uma vez. Medir quatro passagens de 120 segundos em ordem A, B, B, A, retornando à mesma temperatura inicial (±1 °C). Para isolar a filtragem de constantes, executar `adb shell setprop debug.xendroid.skip_redundant_float_consts 0` em A e trocar 0 por 1 em B. A leitura ocorre a cada 30 quadros. Aguardar pelo menos 60 quadros antes de coletar. Restaurar 1 no final. A máscara de fetch é comum a A e B. Para medir a atualização inteira, comparar também com a base.
3. Exportar relatórios e comparar mediana, percentil 5 de FPS, travamentos e erros Vulkan. Conferir sombras, fumaça, menus e texturas com capturas no mesmo ponto. Repetir por 15 minutos para observar queda sustentada.
4. Critério proposto para promover a versão experimental: ganho reproduzível de pelo menos 5% na mediana ou no P5, sem perda acima de 3% no outro indicador, sem nova corrupção visual, piora térmica ou falha. Se o resultado ficar dentro da variação, repetir e não anunciar ganho.
5. Conferir retrato e paisagem, tema azul e verde, fonte 130%, listas vazias, um e dois jogos, troca de favorito durante rolagem, retorno da busca, partida com controle e restauração do driver anterior.

## Próximas decisões por evidência

| Sintoma medido | Local de investigação | Critério |
|---|---|---|
| Picos na primeira passagem | vulkan_pipeline_cache.cc e tempo de espera por pipeline | Comparar primeira e segunda passagens sem pular draws |
| FPS cai ao aquecer | cronograma de CPU, fila Vulkan, estado térmico do Android | Comparar últimos 5 min e preservar P5 |
| Sombras em blocos | vulkan_render_target_cache.cc, resolve e profundidade | Comparar a mesma cena por driver e formato |
| Áudio interrompido | xe_aaudio_audio_driver e contadores de underrun | Comparar falhas por minuto com FPS equivalente |
