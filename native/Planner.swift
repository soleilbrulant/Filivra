// Compile on macOS 26+ with "make apple". No network client, file access or tools.
import Foundation
import FoundationModels

struct Request: Decodable {
    let instructions: String
    let question: String
    let metrics: [String]

    func schema() throws -> GenerationSchema {
        let plan = DynamicGenerationSchema(name: "FinancialPlan", properties: [
            .init(name: "operation", description: "Requested action, abstain if unsupported",
                  schema: .init(name: "Operation", anyOf: ["report", "highest", "lowest", "abstain"])),
            .init(name: "metric", description: "Requested annual metric or unsupported",
                  schema: .init(name: "Metric", anyOf: metrics)),
            .init(name: "tickers", description: "Explicit uppercase symbols, empty if unspecified",
                  schema: .init(arrayOf: .init(type: String.self), maximumElements: 10)),
            .init(name: "years", description: "Fiscal years explicitly requested, as integers",
                  schema: .init(arrayOf: .init(type: Int.self), maximumElements: 5))
        ])
        return try GenerationSchema(root: plan, dependencies: [])
    }
}

@main
struct Planner {
    static func main() async {
        guard SystemLanguageModel.default.isAvailable else { exit(2) }
        do {
            let request: Request
            if CommandLine.arguments.dropFirst() == ["--check"] {
                request = Request(instructions: "Select an annual tool plan. Map Apple to AAPL.",
                                  question: "What was Apple's net profit margin in FY2024?",
                                  metrics: ["revenue", "net_profit_margin", "unsupported"])
            } else {
                let data = FileHandle.standardInput.readDataToEndOfFile()
                request = try JSONDecoder().decode(Request.self, from: data)
            }
            let session = LanguageModelSession(model: SystemLanguageModel.default,
                                                instructions: request.instructions)
            let options: GenerationOptions
            #if compiler(>=6.4)
            if #available(macOS 27.0, *) {
                options = GenerationOptions(samplingMode: .greedy, maximumResponseTokens: 256)
            } else {
                options = GenerationOptions(sampling: .greedy, maximumResponseTokens: 256)
            }
            #else
            options = GenerationOptions(sampling: .greedy, maximumResponseTokens: 256)
            #endif
            let response = try await session.respond(
                to: request.question, schema: request.schema(),
                options: options
            )
            print(response.content.jsonString)
        } catch {
            // Never return system diagnostics, prompts, or model internals to the trace.
            exit(3)
        }
    }
}
