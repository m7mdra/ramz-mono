// Shapes strings with Core Text and writes glyph names and positions; optionally renders lines to PNG.
// Usage: shape <font.ttf> <in.json: [String]> <out.json> [render.png] [lines.json: [String]]
import CoreGraphics
import CoreText
import Foundation
import ImageIO
import UniformTypeIdentifiers

let args = CommandLine.arguments
let fontData = try Data(contentsOf: URL(fileURLWithPath: args[1]))
let cgFont = CGFont(CGDataProvider(data: fontData as CFData)!)!
let unitsPerEm = CGFloat(cgFont.unitsPerEm)
// Size equal to the em square gives positions in font units.
let unitFont = CTFontCreateWithGraphicsFont(cgFont, unitsPerEm, nil, nil)

func line(_ text: String, _ font: CTFont) -> CTLine {
    let attributes: [NSAttributedString.Key: Any] = [NSAttributedString.Key(kCTFontAttributeName as String): font]
    return CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attributes))
}

let texts = try JSONDecoder().decode([String].self, from: Data(contentsOf: URL(fileURLWithPath: args[2])))
var results: [[String: Any]] = []
for text in texts {
    var glyphs: [[String: Any]] = []
    for run in CTLineGetGlyphRuns(line(text, unitFont)) as! [CTRun] {
        let count = CTRunGetGlyphCount(run)
        var ids = [CGGlyph](repeating: 0, count: count)
        var positions = [CGPoint](repeating: .zero, count: count)
        var advances = [CGSize](repeating: .zero, count: count)
        var indices = [CFIndex](repeating: 0, count: count)
        let all = CFRange(location: 0, length: 0)
        CTRunGetGlyphs(run, all, &ids)
        CTRunGetPositions(run, all, &positions)
        CTRunGetAdvances(run, all, &advances)
        CTRunGetStringIndices(run, all, &indices)
        for i in 0..<count {
            glyphs.append([
                "name": (cgFont.name(for: ids[i]) as String?) ?? "gid\(ids[i])",
                "x": Double(positions[i].x), "y": Double(positions[i].y),
                "advance": Double(advances[i].width), "index": indices[i],
            ])
        }
    }
    results.append(["text": text, "glyphs": glyphs])
}
try JSONSerialization.data(withJSONObject: results, options: [.prettyPrinted]).write(to: URL(fileURLWithPath: args[3]))

if args.count > 5 {
    let lines = try JSONDecoder().decode([String].self, from: Data(contentsOf: URL(fileURLWithPath: args[5])))
    let size: CGFloat = 40, rowHeight: CGFloat = 70, margin: CGFloat = 24
    let font = CTFontCreateWithGraphicsFont(cgFont, size, nil, nil)
    let built = lines.map { line($0, font) }
    let width = (built.map { CGFloat(CTLineGetTypographicBounds($0, nil, nil, nil)) }.max() ?? 0) + 2 * margin
    let height = rowHeight * CGFloat(lines.count) + 2 * margin
    let context = CGContext(data: nil, width: Int(width), height: Int(height), bitsPerComponent: 8, bytesPerRow: 0,
                            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    context.fill(CGRect(x: 0, y: 0, width: width, height: height))
    for (row, ctLine) in built.enumerated() {
        let baseline = height - margin - rowHeight * CGFloat(row + 1) + rowHeight * 0.3
        context.setFillColor(CGColor(red: 0.94, green: 0.96, blue: 0.99, alpha: 1))
        context.fill(CGRect(x: margin, y: baseline - size * 0.31, width: width - 2 * margin, height: size * 1.23))
        context.textPosition = CGPoint(x: margin, y: baseline)
        CTLineDraw(ctLine, context)
    }
    let destination = CGImageDestinationCreateWithURL(URL(fileURLWithPath: args[4]) as CFURL, UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(destination, context.makeImage()!, nil)
    CGImageDestinationFinalize(destination)
}
