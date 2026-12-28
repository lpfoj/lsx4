// SPDX-License-Identifier: GPL-2.0-or-later
#import <FirebaseCore/FirebaseCore.h>
#import <FirebaseCrashlytics/FirebaseCrashlytics.h>
#import <UIKit/UIKit.h>

                                                                               
                                                                          
static NSString *const Preference = @"lsx4.ios.crashReports.v1";
static NSString *const DiscardPrevious = @"lsx4.ios.discardCrashReports.v1";
static FIRCrashlytics *crash;
static BOOL booted;
static BOOL paused;
static BOOL warned;

static BOOL allowed(void) {
    return !paused && [NSUserDefaults.standardUserDefaults boolForKey:Preference];
}
static void start(BOOL cold) {
    if (!allowed() || crash) return;
    NSString *path = [NSBundle.mainBundle pathForResource:@"GoogleService-Info" ofType:@"plist"];
    FIROptions *options = path ? [[FIROptions alloc] initWithContentsOfFile:path] : nil;
    if (!options || ![options.projectID isEqual:@"lsx4-diagnostics"] ||
        ![options.bundleID isEqual:@"com.llayerlinux.LSX4RuntimeProbe"] ||
        ![options.bundleID isEqual:NSBundle.mainBundle.bundleIdentifier]) return;
    if (![FIRApp defaultApp]) [FIRApp configureWithOptions:options];
    if (![[FIRApp defaultApp].options.googleAppID isEqual:options.googleAppID]) return;
    crash = [FIRCrashlytics crashlytics];
                                                                                    
    if (cold && ![NSUserDefaults.standardUserDefaults boolForKey:DiscardPrevious])
        [crash sendUnsentReports];
    else
        [crash deleteUnsentReports];
    [NSUserDefaults.standardUserDefaults removeObjectForKey:DiscardPrevious];
#if LSX4_CRASH_QA
    if ([NSProcessInfo.processInfo.arguments containsObject:@"--lsx4-firebase-delivery-test"]) {
        [crash recordError:[NSError errorWithDomain:@"LSX4.QA.iOSDelivery" code:1 userInfo:nil]];
    }
#endif
}
void LSXCrashBoot(void) {
    if (booted) return;
    booted = YES;
    start(YES);
    [NSNotificationCenter.defaultCenter addObserverForName:UIApplicationDidReceiveMemoryWarningNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *_) {
            if (!crash || !allowed() || warned) return;
            warned = YES;
                                                                                 
            [crash recordError:[NSError errorWithDomain:@"LSX4.MemoryWarning" code:1 userInfo:nil]];
        }];
}
                                                    
void LSXCrashSetPreference(int enabled) {
    [NSUserDefaults.standardUserDefaults setBool:enabled != 0 forKey:Preference];
    if (!enabled) {
        [NSUserDefaults.standardUserDefaults setBool:YES forKey:DiscardPrevious];
        if (crash) { paused = YES; [crash deleteUnsentReports]; }
        return;
    }
                                                                                
    start(NO);
}
void LSXCrashTitle(const char *value) {
    if (!crash || !allowed() || !value) return;
    NSString *s = [NSString stringWithUTF8String:value];
    if (![s hasPrefix:@"CUSA"] && ![s hasPrefix:@"PPSA"]) return;
    if (s.length != 9 || [[s substringFromIndex:4] rangeOfCharacterFromSet:
        [[NSCharacterSet characterSetWithCharactersInString:@"0123456789"] invertedSet]].location != NSNotFound) return;
    [crash setCustomValue:s forKey:@"title_id"];
    [crash setCustomValue:@"launch_requested" forKey:@"launch_stage"];
}
void LSXCrashImportFailure(int code) {
    if (crash && allowed())
        [crash recordError:[NSError errorWithDomain:@"LSX4.Import" code:code userInfo:nil]];
}

                                                                   
                                                                               
@interface LSX4CrashBootstrap : NSObject
@end
@implementation LSX4CrashBootstrap
+ (void)load {
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(launched:)
        name:UIApplicationDidFinishLaunchingNotification object:nil];
}
+ (void)launched:(NSNotification *)note { LSXCrashBoot(); }
@end
