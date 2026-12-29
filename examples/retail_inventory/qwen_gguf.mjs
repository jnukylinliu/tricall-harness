// Local Qwen2.5 ChatML adapter. The parent supplies only synthetic Retail prompts.
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";

const require = createRequire(resolve("package.json"));
const runtime = await import(pathToFileURL(require.resolve("node-llama-cpp")).href);
const [modelPath, device, limit] = process.argv.slice(2);
const contextSize = 4096;
const llama = await runtime.getLlama({
    gpu: device === "cpu" ? false : device,
    build: "never", skipDownload: true, progressLogs: false,
    logLevel: runtime.LlamaLogLevel.disabled, vramPadding: 1024 ** 3,
});
const model = await llama.loadModel({
    modelPath, gpuLayers: {fitContext: {contextSize}},
});
if (model.architecture !== "qwen2") throw new Error("Expected Qwen2.5 Instruct GGUF");
const context = await model.createContext({contextSize, threads: 4});
const sequence = context.getSequence();
// Only constrain structure. The model supplies every capability name, SKU and decision.
const object = properties => ({type: "object", properties, required: Object.keys(properties),
    additionalProperties: false});
const string = {type: "string"};
const steps = {type: "array", items: object({
    kind: {enum: ["tool", "skill", "retrieval"]}, name: string, arguments: object({sku: string}),
})};
const schemas = {
    planner: object({steps}),
    evaluator: object({sufficient: {type: "boolean"}, reason: string, additional_steps: steps}),
};
const grammars = new Map();
async function grammarState(phase) {
    if (!phase) return undefined;
    if (!grammars.has(phase)) grammars.set(phase, await llama.createGrammarForJsonSchema(schemas[phase]));
    return new runtime.LlamaGrammarEvaluationState({model, grammar: grammars.get(phase)});
}
const send = value => process.stdout.write(JSON.stringify(value) + "\n");
send({device: llama.gpu || "cpu", gpu_layers: model.gpuLayers, context_size: contextSize,
      runtime: llama.llamaCppRelease, node: process.version});

for await (const line of createInterface({input: process.stdin, crlfDelay: Infinity})) {
    try {
        await sequence.clearHistory();
        const {messages, phase} = JSON.parse(line);
        const prompt = messages.map(m => "<|im_start|>" + m.role + "\n" + m.content +
            "<|im_end|>\n").join("") + "<|im_start|>assistant\n";
        const input = model.tokenize(prompt, true);
        if (input.length + Number(limit) > contextSize) throw new Error("Context limit exceeded");
        const output = [];
        const options = {temperature: 0, seed: 42, yieldEogToken: true,
                         grammarEvaluationState: await grammarState(phase)};
        for await (const token of sequence.evaluate(input, options)) {
            output.push(token);
            if (model.isEogToken(token) || output.length >= Number(limit)) break;
        }
        const finished = model.isEogToken(output.at(-1));
        send({text: model.detokenize(finished ? output.slice(0, -1) : output),
              input: input.length, output: output.length, capped: !finished});
    } catch (error) {
        send({error: error.message});
    }
}
await context.dispose();
await model.dispose();
await llama.dispose();
