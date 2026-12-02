// ignore_for_file: avoid_web_libraries_in_flutter, deprecated_member_use
import 'dart:async';
import 'dart:html' as html;
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'query_image_picker_types.dart';

export 'query_image_picker_types.dart';

Future<PickedQueryImage?> pickQueryImageFile(BuildContext context) async {
  final completer = Completer<PickedQueryImage?>();
  final input = html.FileUploadInputElement()..accept = 'image/*';
  input.onChange.listen((_) {
    final files = input.files;
    if (files == null || files.isEmpty) {
      if (!completer.isCompleted) completer.complete(null);
      return;
    }
    final file = files.first;
    final reader = html.FileReader();
    reader.onLoadEnd.listen((_) {
      final result = reader.result;
      if (result is ByteBuffer) {
        completer.complete(
          PickedQueryImage(fileName: file.name, bytes: Uint8List.view(result)),
        );
      } else if (result is Uint8List) {
        completer.complete(
          PickedQueryImage(fileName: file.name, bytes: result),
        );
      } else if (!completer.isCompleted) {
        completer.complete(null);
      }
    });
    reader.readAsArrayBuffer(file);
  });
  input.click();
  return completer.future;
}
