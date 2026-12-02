import 'dart:io';
import 'package:flutter/material.dart';
import 'query_image_picker_types.dart';

export 'query_image_picker_types.dart';

Future<PickedQueryImage?> pickQueryImageFile(BuildContext context) async {
  final controller = TextEditingController();
  final path = await showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text("Upload Query Image (Local Path)"),
      content: TextField(
        controller: controller,
        decoration: const InputDecoration(
          labelText: "Image File Path",
          hintText: r"C:\path\to\query_image.jpg",
          border: OutlineInputBorder(),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(ctx).pop(null),
          child: const Text("Cancel"),
        ),
        ElevatedButton(
          onPressed: () => Navigator.of(ctx).pop(controller.text.trim()),
          child: const Text("Load & Search"),
        ),
      ],
    ),
  );

  if (path == null || path.isEmpty) return null;
  final file = File(path);
  if (!await file.exists()) {
    throw Exception("File not found: $path");
  }
  final bytes = await file.readAsBytes();
  final name = path.split(Platform.pathSeparator).last;
  return PickedQueryImage(fileName: name, bytes: bytes);
}
