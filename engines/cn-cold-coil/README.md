# CN Cold Coil

Motor de refrigeração independente. O software hospedeiro pode chamar a API Python ou executar o motor como um processo que recebe e devolve JSON.

## Execução

```powershell
python -m pip install .
cn-cold-coil examples/maquina-teste.json examples/condicoes.json -o resultados.json
python -m unittest discover -s tests
```

A API expõe `simulate(config, chamber, ambient)` e `simulate_grid(config, conditions)`. Cada condição tem `chamber_c` e `ambient_c`. O lote preserva a ordem e retorna o estado de cada ponto. Use `status == "converged"` para selecionar resultados do motor e mantenha erros e pontos fora da faixa disponíveis para avaliação.

## Modelo

O motor obtém entalpia, pressões de saturação e propriedades do ar úmido via CoolProp 7.2.0. Calcula sucção, descarga e expansão isentálpica. Integra a condutância requerida dos dois aletados ao longo da trajetória de entalpia em contracorrente equivalente. Resolve Te/Tc fechando as duas condutâncias requeridas contra os UA de projeto. A aproximação úmida usa uma superfície equivalente. O balanço usa a fração declarada da potência elétrica que chega ao refrigerante.

Cada aletado precisa de vazão em m³/h e umidade relativa de entrada de 0 a 1. Informe UA em W/K ou os dados de `geometry` do teste de condutância em `tests/test_motor.py`. Esse modo combina os coeficientes de filme fornecidos pela engenharia com a resistência da parede do tubo e a eficiência de aleta aproximada. Com ventilador selecionado, informe quantidade, curva de pressão estática em Pa por vazão de um ventilador, perda de pressão do aletado na vazão de referência e perda externa nessa mesma vazão. A potência por ventilador é opcional. A potência total fica indisponível quando falta o consumo dos ventiladores.

O compressor exige curvas de vazão mássica em kg/s e potência elétrica em W, com corrente em A opcional. Cada curva tem dez termos na ordem `1, Te, Tc, Te², Te·Tc, Tc², Te³, Te²·Tc, Te·Tc², Tc³`, com temperaturas de orvalho em °C. Use somente coeficientes e faixa validados na mesma base de superaquecimento e subresfriamento. A faixa é `[Te_min, Te_max, Tc_min, Tc_max]`.

## Validação 750LT

`examples/maquina-teste.json` tem dados sintéticos. Para aferir a CN 750LT, use as medições do COILS da revisão que será validada. Falta confirmar os UA de cada aletado, curvas e quantidade de ventiladores, a curva de vazão e potência do compressor e as condições de referência. A potência absorvida do relatório COILS só pode ser comparada com um campo equivalente do motor após conferir a abrangência dessa medição.

Esta versão calcula ciclo DX com condensação a ar a partir de componentes caracterizados. A seleção automática de correlações pela geometria e circuitagem, a perda de pressão do refrigerante, o crescimento de geada e outras famílias de equipamentos exigem modelos adicionais e dados de validação. As pressões são de saturação. A temperatura de descarga depende da fração de potência cedida ao refrigerante.

Referências públicas do modelo de propriedades e do tratamento de superfícies úmidas. [CoolProp](https://coolprop.org/coolprop/HighLevelAPI) · [EnergyPlus Engineering Reference](https://energyplus.readthedocs.io/en/v26.2.0/guides/engineering-reference/15.2-coils.html)
