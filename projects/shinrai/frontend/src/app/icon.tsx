import { ImageResponse } from "next/og";

export const size = { width: 32, height: 32 };
export const contentType = "image/png";

// The favicon is the hanko: 信 in a terracotta ring on cream (brand mark).
export default function Icon() {
    return new ImageResponse(
        (
            <div
                style={{
                    width: "100%",
                    height: "100%",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    background: "#faf6f0",
                }}
            >
                <div
                    style={{
                        width: 28,
                        height: 28,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        border: "2px solid #c45c3e",
                        borderRadius: 9999,
                        color: "#c45c3e",
                        fontSize: 16,
                        fontWeight: 700,
                        transform: "rotate(-3deg)",
                    }}
                >
                    信
                </div>
            </div>
        ),
        { ...size },
    );
}
