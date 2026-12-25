function required(name: string, value: string | undefined): string {
  if (!value) {
    throw new Error(`Missing required environment variable: ${name}`);
  }
  return value;
}

export const env = {
  apiUrl: required(
    "NEXT_PUBLIC_API_URL",
    process.env.NEXT_PUBLIC_API_URL
  ).replace(/\/$/, ""),

  cloudinaryCloudName: required(
    "NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME",
    process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME
  ),

  cloudinaryUploadPreset: required(
    "NEXT_PUBLIC_CLOUDINARY_UPLOAD_PRESET",
    process.env.NEXT_PUBLIC_CLOUDINARY_UPLOAD_PRESET
  ),
} as const;