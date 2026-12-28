"""Execute published-tail decision, authoritative map lookup and original CFG lowering."""
import hashlib,json,subprocess,sys,tempfile,unittest,os
from pathlib import Path
G=Path(os.environ.get('LSX4_TEST_REPO_ROOT',Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(G))
from tests.test_ps4_shader_mbcnt_execution import compiler_command
def body(text,sig):
 start=text.index('{',text.index(sig));end=start+1;depth=1
 while depth:depth+=(text[end]=='{')-(text[end]=='}');end+=1
 return text[start:end]

class CachedTailExecution(unittest.TestCase):
 def test_actual_source_contract(self):
  with tempfile.TemporaryDirectory(prefix='lsx4-cached-tail-proof-') as output:
   H=Path(output)
   frontend=Path(os.environ.get('LSX4_TEST_FRONTEND_SOURCE',G/'build/l65/fex-source/FEXCore/Source/Interface/Core/Frontend.cpp')).read_text(encoding='utf-8')
   lookup=(G/'build/l65/fex-source/FEXCore/Source/Interface/Core/LookupCache.h').read_text(encoding='utf-8')
   opcode=(G/'build/l65/fex-source/FEXCore/Source/Interface/Core/OpcodeDispatcher.cpp').read_text(encoding='utf-8')
   source=r'''
   #include <algorithm>
   #include <array>
   #include <cassert>
   #include <cstdint>
   #include <cstdio>
   #include <map>
   #include <optional>
   #include <set>
   #include <vector>
   struct LookupCacheReadLockToken{int* active;explicit LookupCacheReadLockToken(int* a):active(a){++*active;}~LookupCacheReadLockToken(){--*active;}};
   struct GuestMap {
    int active=0;unsigned reads=0;
    LookupCacheReadLockToken AcquireReadLock(){++reads;return LookupCacheReadLockToken(&active);}
    struct BlockEntry{uint64_t HostCode;};std::map<uint64_t,BlockEntry>BlockList;
    const BlockEntry*FindBlock(uint64_t Address,const LookupCacheReadLockToken&) MAP_FIND
   };
   struct Cache{GuestMap* Shared;unsigned mutated=0;template<class Thread>uint64_t FindBlock(Thread*,uint64_t rip){++mutated;auto lk=Shared->AcquireReadLock();auto*b=Shared->FindBlock(rip,lk);return b?b->HostCode:0;}};
   struct ThreadType{Cache*LookupCache;};struct AOT{bool IsGeneratingCache=false;};
   struct Context{AOT cache;AOT&GetCodeCache(){return cache;}};
   struct DecodeResult{std::vector<uint64_t>decoded;std::set<uint64_t>published,visited;};
   DecodeResult Decode(Context*CTX,ThreadType*Thread,bool EnableCodeCacheValidation,std::vector<uint64_t>input){
    std::set<uint64_t>BlocksToDecode(input.begin(),input.end()),VisitedBlocks;
    struct {std::set<uint64_t>EntryPoints;}BlockInfo{BlocksToDecode};
    bool EntryBlock=true;DecodeResult result;
    while(!BlocksToDecode.empty()){
     auto BlockDecodeIt=BlocksToDecode.begin();uint64_t RIPToDecode=*BlockDecodeIt;BlocksToDecode.erase(BlockDecodeIt);
     DECODE_DECISION
     result.decoded.push_back(RIPToDecode);EntryBlock=false;
    }
    result.published=BlockInfo.EntryPoints;result.visited=VisitedBlocks;return result;
   }
   enum class OpSize{i32Bit,i64Bit};enum class BranchHint{Call,Normal};enum class CondClass{NEQ};
   struct Operand{int64_t value;int64_t Literal()const{return value;}};
   struct Instruction{uint64_t PC;unsigned InstSize;std::array<Operand,1>Src;unsigned OP;};
   #define OpcodeArgs const Instruction* Op
   #define LOGMAN_THROW_A_FMT(cond,...) assert(cond)
   struct DecodedBlocks {
    uint64_t Entry=0,Size=0,NumInstructions=0;Instruction* DecodedInstructions=nullptr;
    int BlockStatus=0;bool DeferPendingInterrupt=false;
   };
   struct TargetDecoder {
    std::set<uint64_t>VisitedBlocks,CurrentBlockTargets;
    struct {std::vector<DecodedBlocks>Blocks;std::set<uint64_t>EntryPoints;}BlockInfo;
    Instruction instruction{0,1,{{0}},0};Instruction* DecodeInst=&instruction;
    uint64_t NextBlockStartAddress=~0ULL;
    void AddBranchTarget(uint64_t Target) ADD_TARGET_BODY
   };
   namespace IR{struct IROp_CondJump{};}
   template<class T>struct IRPair{int id=0;};
   struct Builder{
    using Ref=int;static constexpr Ref InvalidNode=0;
    struct JumpTarget{Ref BlockEntry;bool IsEntryPoint;};std::map<uint64_t,JumpTarget>JumpTargets;
    struct Exit{uint64_t rip;BranchHint hint;uint64_t returnpc;Ref returnNode;};
    std::vector<Exit>exits;std::vector<Ref>internal;std::vector<uint64_t>pushed;
    OpSize size=OpSize::i64Bit;bool BlockSetRIP=false,Multiblock=true,NeedsBlockEnd=false;int flushes=0,serial=10,current=1,trueNode=0,falseNode=0;
    void CalculateDeferredFlags(){}void FlushRegisterCache(){++flushes;}OpSize GetGPROpSize(){return size;}
    uint64_t pc(const Instruction* op,int64_t offset=0){auto v=op->PC+op->InstSize+offset;return size==OpSize::i32Bit?v&0xffffffffu:v;}
    uint64_t GetRelocatedPC(const Instruction*op){return pc(op);}
    Ref GetCurrentBlock(){return current;}void SetCurrentCodeBlock(Ref r){current=r;}void StartNewBlock(){}
    Ref CreateNewCodeBlockAtEnd(){return ++serial;}Ref CreateNewCodeBlockAfter(Ref){return ++serial;}
    Ref GetNewJumpBlock(uint64_t rip){return JumpTargets.at(rip).BlockEntry;}
    Ref Jump(Ref r=0){if(r)internal.push_back(r);return ++serial;}void SetJumpTarget(Ref,Ref){}
    std::optional<CondClass>DecodeNZCVCondition(unsigned){return CondClass::NEQ;}
    IRPair<IR::IROp_CondJump>CondJumpNZCV(CondClass){return {++serial};}
    IRPair<IR::IROp_CondJump>CondJumpBit(int,int,bool){return {++serial};}
    int LoadPFRaw(bool,bool){return 0;}
    void SetTrueJumpTarget(IRPair<IR::IROp_CondJump>,Ref r){trueNode=r;}
    void SetFalseJumpTarget(IRPair<IR::IROp_CondJump>,Ref r){falseNode=r;}
    void Push(OpSize,uint64_t value){pushed.push_back(value);}
    void ExitRelocatedPC(const Instruction*op,int64_t offset=0,BranchHint hint=BranchHint::Normal,uint64_t retpc=0,Ref returnNode=0){exits.push_back({pc(op,offset),hint,retpc,returnNode});}
    void JUMPOp(OpcodeArgs) JUMP_BODY
    void CondJUMPOp(OpcodeArgs) COND_BODY
    void CALLOp(OpcodeArgs) CALL_BODY
   };
   int main(){
    GuestMap map;map.BlockList[0x2000]={0xaa000};Cache cache{&map};ThreadType thread{&cache};Context ctx;
    auto run=Decode(&ctx,&thread,false,{0x1000,0x2000,0x3000});
    assert((run.decoded==std::vector<uint64_t>{0x1000,0x3000}));assert(!run.published.contains(0x2000));assert(run.visited.contains(0x2000));
    assert(map.reads==2 && map.active==0 && cache.mutated==0); // No additional lookup for the root.
    // Root stays mandatory even if already present (race/single-step); zero address is not a hit.
    map.BlockList[0x1000]={0xbb000};map.BlockList[0x3000]={0};
    run=Decode(&ctx,&thread,false,{0x1000,0x2000,0x3000});assert(run.decoded.front()==0x1000&&run.decoded.size()==2);
    // AOT and validation remain independent of prior runtime cache state.
    ctx.cache.IsGeneratingCache=true;auto before=map.reads;
    assert(Decode(&ctx,&thread,false,{0x1000,0x2000}).decoded.size()==2&&map.reads==before);
    ctx.cache.IsGeneratingCache=false;assert(Decode(&ctx,&thread,true,{0x1000,0x2000}).decoded.size()==2&&map.reads==before);
    // Invalidation/current-map reset re-enables decoding; the decision stores no host pointer.
    map.BlockList.erase(0x2000);assert(Decode(&ctx,&thread,false,{0x1000,0x2000}).decoded.size()==2);
    map.BlockList[0x2000]={0xcc000};assert(Decode(&ctx,&thread,false,{0x1000,0x2000}).decoded.size()==1);
    GuestMap replacement;cache.Shared=&replacement;assert(Decode(&ctx,&thread,false,{0x1000,0x2000}).decoded.size()==2);cache.Shared=&map;
    // Execute original AddBranchTarget: later backward edges to an outlined target
    // remain external, and unrelated interior targets still split at instructions.
    TargetDecoder td;td.VisitedBlocks.insert(0x2000);td.AddBranchTarget(0x2000);
    assert(td.CurrentBlockTargets.empty()&&td.BlockInfo.Blocks.empty());
    std::array<Instruction,3> ins{{{0x1800,5,{{0}},0},{0x1805,3,{{0}},0},{0x1808,2,{{0}},0}}};
    td.BlockInfo.Blocks.push_back({0x1800,10,3,ins.data(),0,false});
    td.AddBranchTarget(0x1805);assert(td.BlockInfo.Blocks.size()==2);
    assert(td.BlockInfo.Blocks[0].Size==5&&td.BlockInfo.Blocks[1].Entry==0x1805&&td.BlockInfo.Blocks[1].NumInstructions==2);
    td.AddBranchTarget(0x1806);assert(td.VisitedBlocks.contains(0x1806)&&td.BlockInfo.Blocks.size()==2);
    // A later CALL may reinsert its return RIP into EntryPoints after AddBranchTarget
    // declined a visited target. Actual finalization only annotates emitted blocks.
    td.AddBranchTarget(0x2000);td.BlockInfo.EntryPoints.insert(0x2000);
    unsigned published=0;for(auto&block:td.BlockInfo.Blocks)published+=td.BlockInfo.EntryPoints.contains(block.Entry);
    assert(published==0&&td.CurrentBlockTargets.empty());
    // A newly decoded lower extent can later contain an outlined RIP; no split is
    // required because all branches to it stay external. This only limits savings.
    td.BlockInfo.Blocks.push_back({0x1ff0,32,0,nullptr,0,false});td.AddBranchTarget(0x2000);
    assert(td.BlockInfo.Blocks.size()==3&&td.CurrentBlockTargets.empty());
    // Actual lowering uses an external guest-RIP exit when the decoded target is absent.
    Instruction jump{0x1000,5,{{0xffb}},0xe9};Builder j;j.JUMPOp(&jump);
    assert(j.exits.size()==1&&j.exits[0].rip==0x2000&&j.internal.empty());
    Builder local;local.JumpTargets[0x2000]={7,false};local.JUMPOp(&jump);assert(local.exits.empty()&&local.internal==std::vector<int>{7});
    Instruction cond{0x1000,2,{{0xffe}},0x75};Builder c;c.JumpTargets[0x1002]={9,false};c.CondJUMPOp(&cond);
    assert(c.exits.size()==1&&c.exits[0].rip==0x2000&&c.falseNode==9&&c.flushes==1);
    Builder both;both.CondJUMPOp(&cond);assert(both.exits.size()==2&&both.exits[0].rip==0x2000&&both.exits[1].rip==0x1002);
    Instruction call{0x1000,5,{{0x1ffb}},0xe8};Builder b;b.CALLOp(&call);
    assert(b.pushed==std::vector<uint64_t>{0x1005});assert(b.exits.size()==1&&b.exits[0].rip==0x3000&&b.exits[0].returnpc==0x1005&&b.exits[0].returnNode==0);
    Builder inner;inner.JumpTargets[0x1005]={17,true};inner.CALLOp(&call);assert(inner.exits[0].returnNode==17);
    // Runtime dispatcher resolves the external RIP after invalidation, never old native address.
    map.BlockList[0x2000]={0xdd000};assert(cache.FindBlock(&thread,j.exits[0].rip)==0xdd000);
    map.BlockList.erase(0x2000);assert(cache.FindBlock(&thread,j.exits[0].rip)==0);
    // 32-bit underflow keeps original architectural wrapping on an external edge.
    Instruction wrapped{1,2,{{-10}},0xe9};Builder w;w.size=OpSize::i32Bit;w.JUMPOp(&wrapped);assert(w.exits[0].rip==0xfffffff9);
    puts("PASS actual decoder decision + JMP/conditional/CALL lowering: current published tails external; root/AOT/validation intact; invalidation/reset misses; return address preserved; no native pointer capture;32-bit wrapping");
   }
   '''
   source=source.replace('MAP_FIND',body(lookup,'const BlockEntry* FindBlock(uint64_t Address,'))
   start=frontend.index('    VisitedBlocks.emplace(RIPToDecode);',frontend.index('void Decoder::DecodeInstructionsAtEntry'))
   end=frontend.index('    auto BlockSuccIt',start)
   source=source.replace('DECODE_DECISION',frontend[start:end])
   for tag,sig in [('JUMP_BODY','void OpDispatchBuilder::JUMPOp('),('COND_BODY','void OpDispatchBuilder::CondJUMPOp('),('CALL_BODY','void OpDispatchBuilder::CALLOp(')]:source=source.replace(tag,body(opcode,sig))
   source=source.replace('ADD_TARGET_BODY',body(frontend,'void Decoder::AddBranchTarget('))
   (H/'execution-repro.cpp').write_text(source,encoding='utf-8',newline='\n')
   with tempfile.TemporaryDirectory(prefix='lsx4-cached-tail-') as temp:
    temp=Path(temp);exe=temp/'test.exe';cmd,env,msvc=compiler_command()
    flags=[str(H/'execution-repro.cpp'),f'/Fe:{exe}',f'/Fo:{temp}/test.obj'] if msvc else [str(H/'execution-repro.cpp'),'-o',str(exe)]
    result=subprocess.run(cmd+flags,env=env,cwd=temp,capture_output=True,text=True,timeout=90);(H/'compile.log').write_text(result.stdout+result.stderr);result.check_returncode()
    result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=30);(H/'execution.log').write_text(result.stdout+result.stderr);print(result.stdout+result.stderr);result.check_returncode()
   (H/'test-manifest.json').write_text(json.dumps({'status':'PASS','inputs':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(os.environ.get('LSX4_TEST_FRONTEND_SOURCE',G/'build/l65/fex-source/FEXCore/Source/Interface/Core/Frontend.cpp')),G/'build/l65/fex-source/FEXCore/Source/Interface/Core/LookupCache.h',G/'build/l65/fex-source/FEXCore/Source/Interface/Core/OpcodeDispatcher.cpp']},'scope':'actual decoder decision and unchanged branch lowering bodies; evaluating IR sink; not ARM native integration or live FPS proof'},indent=2))

if __name__=="__main__":unittest.main()
