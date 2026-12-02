import 'dart:typed_data';

class PickedQueryImage {
  final String fileName;
  final Uint8List bytes;

  const PickedQueryImage({
    required this.fileName,
    required this.bytes,
  });
}
