// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#import <TargetConditionals.h>
#if TARGET_OS_IOS
#import <UIKit/UIKit.h>

void LSX4InstallSystemTextInput(UIView* host);
#endif
