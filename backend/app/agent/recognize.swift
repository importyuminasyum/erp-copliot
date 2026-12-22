// macOS Vision. 파일 내용은 표준 입력으로만 받으며 결과는 JSON으로 반환한다.
import Foundation
import Vision
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

enum ScanFailure: Error { case input, size, languages }

struct Item: Encodable {
    let text: String
    let confidence: Float
    let rect: [Double]
}
struct Page: Encodable {
    let preview: String
    let lines: [Item]
    let codes: [Item]
}

func recognize(_ image: CGImage, languages: [String]) throws -> [Item] {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    let locales = try request.supportedRecognitionLanguages()
    guard locales.contains("ko-KR") else { throw ScanFailure.languages }
    request.recognitionLanguages = languages
    try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
    let lines = (request.results ?? []).compactMap { observation -> Item? in
        guard let best = observation.topCandidates(1).first else { return nil }
        let b = observation.boundingBox
        return Item(text: best.string, confidence: best.confidence,
                    rect: [b.minX, 1 - b.maxY, b.width, b.height])
    }
    guard lines.count <= 750 else { throw ScanFailure.size }
    return lines
}

func scan(_ image: CGImage) throws -> Page {
    let lines = try recognize(image, languages: ["ko-KR", "en-US"])
    // 품번 확인용 보조 판독이다. 주 판독의 행과 글자를 직접 바꾸지 않는다.
    let codes = (try? recognize(image, languages: ["en-US"])) ?? []
    let data = NSMutableData()
    guard let out = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil)
        else { throw ScanFailure.input }
    CGImageDestinationAddImage(out, image, [kCGImageDestinationLossyCompressionQuality: 0.83] as CFDictionary)
    guard CGImageDestinationFinalize(out) else { throw ScanFailure.input }
    return Page(preview: data.base64EncodedString(), lines: lines, codes: codes)
}

func read(_ bytes: Data) throws -> [Page] {
    if bytes.starts(with: Data("%PDF-".utf8)) {
        guard let provider = CGDataProvider(data: bytes as CFData), let pdf = CGPDFDocument(provider),
              !pdf.isEncrypted else { throw ScanFailure.input }
        guard (1...5).contains(pdf.numberOfPages) else { throw ScanFailure.size }
        return try (1...pdf.numberOfPages).map { i in
            try autoreleasepool {
                guard let page = pdf.page(at: i) else { throw ScanFailure.input }
                let box = page.getBoxRect(.cropBox)
                guard box.width > 0, box.height > 0 else { throw ScanFailure.input }
                #if PORTAL_OCR
                let ratio = 2700.0 / max(box.width, box.height)
                #else
                let ratio = 2240.0 / max(box.width, box.height)
                #endif
                let rotated = page.rotationAngle % 180 != 0
                let w = Int(((rotated ? box.height : box.width) * ratio).rounded())
                let h = Int(((rotated ? box.width : box.height) * ratio).rounded())
                guard let ctx = CGContext(data:nil, width:w, height:h, bitsPerComponent:8, bytesPerRow:0,
                       space: CGColorSpaceCreateDeviceRGB(), bitmapInfo:CGImageAlphaInfo.noneSkipLast.rawValue)
                    else { throw ScanFailure.input }
                let rect = CGRect(x:0, y:0, width:w, height:h)
                ctx.setFillColor(gray:1, alpha:1)
                ctx.fill(rect)
                ctx.concatenate(page.getDrawingTransform(.cropBox, rect:rect, rotate:0, preserveAspectRatio:true))
                ctx.drawPDFPage(page)
                guard let img = ctx.makeImage() else { throw ScanFailure.input }
                return try scan(img)
            }
        }
    }
    guard let src = CGImageSourceCreateWithData(bytes as CFData, nil), CGImageSourceGetCount(src) == 1,
          let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any],
          let w = props[kCGImagePropertyPixelWidth] as? Int, let h = props[kCGImagePropertyPixelHeight] as? Int,
          w > 0, h > 0, w <= 18000, h <= 18000, w*h <= 40000000 else { throw ScanFailure.size }
    let opts: [CFString:Any] = [kCGImageSourceCreateThumbnailFromImageAlways:true,
        kCGImageSourceCreateThumbnailWithTransform:true, kCGImageSourceThumbnailMaxPixelSize:2240]
    guard let image = CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary)
        else { throw ScanFailure.input }
    return [try scan(image)]
}

do {
    let pages = try read(FileHandle.standardInput.readDataToEndOfFile())
    FileHandle.standardOutput.write(try JSONEncoder().encode(pages))
} catch ScanFailure.size {
    exit(3)
} catch ScanFailure.languages {
    exit(4)
} catch {
    exit(2)
}
