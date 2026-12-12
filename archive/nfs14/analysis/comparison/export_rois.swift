// Local CPU-only artifact export. Copies decoded source pixel bytes verbatim;
// each source pixel becomes an integer 2x2 or 4x4 block. No CGContext resampling,
// color conversion, game rendering, sharpening or external dependency is used.
import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

struct ROI: Decodable { let id: String; let label: String; let box: [Int] }
enum Failure: Error { case invalid(String) }

func writePNG(_ image: CGImage, _ path: URL) throws {
    guard let out = CGImageDestinationCreateWithURL(path as CFURL, UTType.png.identifier as CFString, 1, nil) else {
        throw Failure.invalid("PNG destination: \(path.path)")
    }
    CGImageDestinationAddImage(out, image, nil)
    guard CGImageDestinationFinalize(out) else { throw Failure.invalid("PNG write: \(path.path)") }
}

func makeImage(_ data: Data, _ width: Int, _ height: Int, like source: CGImage) throws -> CGImage {
    guard let provider = CGDataProvider(data: data as CFData), let cs = source.colorSpace,
          let image = CGImage(width: width, height: height, bitsPerComponent: source.bitsPerComponent,
                              bitsPerPixel: source.bitsPerPixel, bytesPerRow: width * 4,
                              space: cs, bitmapInfo: source.bitmapInfo, provider: provider,
                              decode: nil, shouldInterpolate: false, intent: source.renderingIntent) else {
        throw Failure.invalid("CGImage creation")
    }
    return image
}

let root = URL(fileURLWithPath: CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : FileManager.default.currentDirectoryPath)
let rois = try JSONDecoder().decode([ROI].self, from: Data(contentsOf: root.appendingPathComponent("rois.json")))
let modes = ["off", "ssaa", "fxaa", "smaa"]
var originals: [String: CGImage] = [:]
var pixels: [String: Data] = [:]
var exports: [String] = []
for mode in modes {
    let path = root.appendingPathComponent("compare/\(mode).png")
    guard let src = CGImageSourceCreateWithURL(path as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(src, 0, nil),
          image.width == 1280, image.height == 720, image.bitsPerComponent == 8,
          image.bitsPerPixel == 32, let provider = image.dataProvider, let data = provider.data else {
        throw Failure.invalid("Unsupported source \(mode); expected decoded 1280x720 8-bit/32-bpp PNG")
    }
    originals[mode] = image; pixels[mode] = data as Data
}
// A 2x2 unscaled sheet. Layout: off/SSAA above FXAA/SMAA; all image pixels
// are copied, with no colored border or label drawn over the game picture.
var fullSheet=Data(count:2560*1440*4)
for (i,mode) in modes.enumerated() {
    let image=originals[mode]!, data=pixels[mode]!
    for y in 0..<720 {
        let si=y*image.bytesPerRow, di=((i/2*720+y)*2560+(i%2)*1280)*4
        fullSheet.replaceSubrange(di..<(di+1280*4),with:data[si..<(si+1280*4)])
    }
}
try writePNG(makeImage(fullSheet,2560,1440,like:originals["off"]!),root.appendingPathComponent("contact-sheet.png"))
exports.append("contact-sheet.png")
for roi in rois {
    guard roi.box.count == 4 else { throw Failure.invalid("ROI bounds") }
    let x=roi.box[0], y=roi.box[1], w=roi.box[2], h=roi.box[3]
    guard x >= 0, y >= 0, w > 0, h > 0, x+w <= 1280, y+h <= 720 else { throw Failure.invalid("ROI out of bounds") }
    for zoom in [2,4] {
        let dw=w*zoom, dh=h*zoom
        var sheet=Data(count:dw*4*dh*4)
        for (i,mode) in modes.enumerated() {
            let source = originals[mode]!, data = pixels[mode]!, row = source.bytesPerRow
            var out = Data(count:dw*dh*4)
            out.withUnsafeMutableBytes { (dst: UnsafeMutableRawBufferPointer) in
                data.withUnsafeBytes { (src: UnsafeRawBufferPointer) in
                    for yy in 0..<dh { for xx in 0..<dw {
                        let si=(y+yy/zoom)*row+(x+xx/zoom)*4, di=(yy*dw+xx)*4
                        for c in 0..<4 { dst[di+c]=src[si+c] }
                    }}
                }
            }
            let result = try makeImage(out,dw,dh,like:source)
            let file=root.appendingPathComponent("compare/roi-\(roi.id)-\(mode)-\(zoom)x.png")
            try writePNG(result,file)
            // Round-trip proof uses the same ImageIO provider contract as input.
            guard let checkSource=CGImageSourceCreateWithURL(file as CFURL,nil),
                  let check=CGImageSourceCreateImageAtIndex(checkSource,0,nil),
                  let checkData=check.dataProvider?.data else { throw Failure.invalid("ROI readback") }
            let verified=checkData as Data
            guard check.bitmapInfo == result.bitmapInfo, check.bytesPerRow == dw*4, verified == out else {
                throw Failure.invalid("PNG roundtrip changed bytes: \(file.lastPathComponent)")
            }
            for yy in 0..<dh {
                let si=yy*dw*4, di=(yy*dw*4+i*dw)*4
                sheet.replaceSubrange(di..<(di+dw*4),with:out[si..<(si+dw*4)])
            }
            exports.append("compare/"+file.lastPathComponent)
            print("Verified pixel-exact nearest export \(file.lastPathComponent) \(dw)x\(dh)")
        }
        let name="roi-\(roi.id)-four-modes-\(zoom)x.png"
        try writePNG(makeImage(sheet,dw*4,dh,like:originals["off"]!),root.appendingPathComponent(name))
        exports.append(name)
    }
}
let manifest: [String:Any] = ["method":"Decoded source bytes copied verbatim; exact integer nearest-neighbor replication; individual PNG roundtrips byte-verified", "four_mode_order":modes,"contact_sheet_layout":[["off","ssaa"],["fxaa","smaa"]],"exports":exports]
try JSONSerialization.data(withJSONObject:manifest,options:[.prettyPrinted,.sortedKeys]).write(to:root.appendingPathComponent("roi-export-manifest.json"))
