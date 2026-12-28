import 'package:flutter/widgets.dart';

import 'app.dart';
import 'host/channel_host.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(Lsx4App(host: ChannelHost()));
}
